"""Trip performance: in-slip / out-of-slip per stand, per trip, per interval kedalaman (halaman 'Trip Performance')."""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import wellbore as wbg
from ..core import sections as sec
from ..core import tally as tly
from ..core import tally_file as tfile
from ..core import trips as tp
from ..core import trip_bench as tb
from ..core.data import load_survey, load_time, time_range
from ..ingest.parser import min_curvature
from ..db import get_db
from ..ingest import tnd_excel
from ..models import Setting, TndRef, TripLabel, User
from ..security import audit, current_user, require
from .monitor import _t, _well

router = APIRouter(prefix="/api", tags=["trips"])
TARGET_KEY = "trip_targets"
DEFAULT_SPAN = timedelta(days=7)
MAX_SPAN = timedelta(days=14)
CHANNELS = ["hookload", "bit_depth", "hole_depth", "flow_in"]


def trip_frame(db: Session, wid: int, t0, t1) -> pd.DataFrame:
    """Resolusi 2 detik (data 1 detik dirata-rata 2 detik; data lebih jarang tetap per sampel aslinya)."""
    return load_time(db, wid, t0, t1, bucket_s=2, channels=CHANNELS)


def targets(db: Session) -> dict:
    s = db.get(Setting, TARGET_KEY)
    return tp.merge_targets(s.value if s else None)


@router.get("/trip-targets")
def get_targets(db: Session = Depends(get_db), _: User = Depends(current_user)):
    s = db.get(Setting, TARGET_KEY)
    return {"value": targets(db), "defaults": tp.merge_targets(None), "updated_by": s.proposed_by if s else "",
            "updated_at": s.updated_at.isoformat() if s and s.updated_at else None}


class TargetsIn(BaseModel):
    value: dict


def _num(v, lo, hi, name):
    if v in (None, ""):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise HTTPException(400, f"{name} harus angka")
    if not lo < x <= hi:
        raise HTTPException(400, f"{name} di luar rentang wajar ({lo}–{hi})")
    return x


@router.put("/trip-targets")
def put_targets(body: TargetsIn, db: Session = Depends(get_db), u: User = Depends(require("threshold_edit"))):
    """Target trip diisi manual dan boleh diubah kapan saja (tanpa alur persetujuan); tercatat di audit log."""
    v = body.value
    clean = {"gross_ft_h": _num(v.get("gross_ft_h"), 0, 5000, "Gross speed")}
    clean["drag_klb"] = _num(v.get("drag_klb"), 0, 100, "Batas drag")
    clean["overpull_klb"] = _num(v.get("overpull_klb"), 0, 100, "Batas overpull")
    lim = {"jph": (0, 60), "in_min": (0, 60), "move_min": (0, 60)}
    for unit in tp.UNITS:
        clean[unit] = {}
        for loc in ("cased", "open"):
            d = (v.get(unit) or {}).get(loc) or {}
            clean[unit][loc] = {k: _num(d.get(k), *lim[k], f"{unit}/{loc}/{k}") for k in lim}
    s = db.get(Setting, TARGET_KEY) or Setting(key=TARGET_KEY, value={})
    s.value, s.status, s.proposed_by = clean, "active", u.username
    db.merge(s)
    audit(db, u.username, "trip_targets", str(clean))
    db.commit()
    return get_targets(db, u)


def _labels(db: Session, wid: int) -> list[dict]:
    return [{"id": x.id, "dir": x.dir, "start": x.start, "end": x.end, "label": x.label}
            for x in db.scalars(select(TripLabel).where(TripLabel.well_id == wid).order_by(TripLabel.id.desc()))]


class TripLabelIn(BaseModel):
    dir: str
    start: datetime
    end: datetime
    label: str | None = None      # kosong = kembali ke label otomatis


@router.put("/wells/{wid}/trip-label")
def put_trip_label(wid: int, body: TripLabelIn, db: Session = Depends(get_db), u: User = Depends(require("event_label"))):
    """Label jenis trip manual (mengganti label lama untuk trip yang sama)."""
    w = _well(db, wid)
    if body.dir not in ("TIH", "TOH") or body.start.tzinfo is None or body.end.tzinfo is None or body.end <= body.start:
        raise HTTPException(400, "Trip tidak valid")
    if body.label and body.label not in tp.TRIP_LABELS:
        raise HTTPException(400, "Label trip tidak dikenal")
    trip = {"dir": body.dir, "start": body.start, "end": body.end}
    for x in _labels(db, wid):
        if tp.same_trip(trip, x):
            db.delete(db.get(TripLabel, x["id"]))
    if body.label:
        db.add(TripLabel(well_id=wid, label=body.label, created_by=u.username, **trip))
    audit(db, u.username, "trip_label", f"{w.name}: {body.dir} {body.start.isoformat()} → {body.label or 'otomatis'}")
    db.commit()
    return {"ok": True}


@router.get("/wells/{wid}/trips")
def trip_performance(wid: int, t0: str | None = None, t1: str | None = None,
                     unit: str = Query("auto", pattern="^(auto|stand|joint)$"),
                     target: str = Query("rig", pattern="^(rig|manual|period)$"),
                     basis: str = Query("p75", pattern="^(p75|p50)$"), db: Session = Depends(get_db),
                     _: User = Depends(current_user)):
    w = _well(db, wid)
    lo, hi = time_range(db, w.id)
    if lo is None:
        return {"empty": True}
    b = min(_t(t1) or hi, hi)
    a = max(_t(t0) or (b - DEFAULT_SPAN), lo)
    if b <= a:
        raise HTTPException(400, "Rentang waktu tidak valid")
    if b - a > MAX_SPAN:
        raise HTTPException(400, f"Rentang maksimal {MAX_SPAN.days} hari (data 1–2 detik)")
    df = trip_frame(db, w.id, a, b)
    # shoe: section yang aktif di akhir periode (lubang terdalam), selain itu shoe sumur
    hmax = float(df["hole_depth"].max()) if "hole_depth" in df and df["hole_depth"].notna().any() else None
    row = sec.section_at(w.sections, hmax, b) or {}
    shoe = row.get("shoe_md") or w.shoe_md
    bench = lambda u: tb.benchmark(db, w, u, row.get("hole_size"), basis)
    res = tp.analyze(df, shoe_md=shoe, unit=unit, targets=targets(db), target_mode=target, bench=bench)
    tp.apply_labels(res["trips"], _labels(db, w.id))
    res["trip_labels"] = tp.TRIP_LABELS
    return {"empty": False, "well": w.name, "t0": pd.Timestamp(a).isoformat(), "t1": pd.Timestamp(b).isoformat(),
            "data_start": pd.Timestamp(lo).isoformat(), "data_end": pd.Timestamp(hi).isoformat(), "shoe_md": shoe, "shoe_label": _shoe_label(w, shoe),
            "target_mode": target, "basis": basis, "hole_size": row.get("hole_size"), **res}


@router.get("/wells/{wid}/trips/hookload")
def trip_hookload(wid: int, t0: str, t1: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Klien 20 Des: hookload & bit depth terhadap waktu untuk satu trip (grafik di bawah Hookload vs depth).
    ≤ 6 jam: data 2 dtk; lebih panjang: rata-rata 10 dtk (maks 24 jam)."""
    w = _well(db, wid)
    a, b = _t(t0), _t(t1)
    if a is None or b is None or b <= a:
        raise HTTPException(400, "Rentang waktu tidak valid")
    if b - a > timedelta(hours=24):
        raise HTTPException(400, "Rentang maksimal 24 jam")
    step = 2 if b - a <= timedelta(hours=6) else 10
    df = load_time(db, w.id, a, b, bucket_s=step, channels=["hookload", "bit_depth", "flow_in"])
    if df.empty:
        return {"t": [], "hookload": [], "bit_depth": [], "flow_in": [], "step_s": step}
    df = df.dropna(subset=["hookload", "bit_depth"], how="all")
    r = lambda c, k=1: [None if pd.isna(v) else round(float(v), k) for v in df[c]] if c in df else [None] * len(df)
    return {"t": [pd.Timestamp(x).isoformat() for x in df.index], "hookload": r("hookload"), "bit_depth": r("bit_depth"),
            "flow_in": r("flow_in", 0), "step_s": step}


@router.get("/wells/{wid}/deviation")
def deviation(wid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Kolom 'Deviation data' (format SLB hal. 5): inklinasi & DLS per stasiun survey vs MD.
    DLS / TVD yang kosong dihitung minimum curvature dari MD, Inc, Azi."""
    w = _well(db, wid)
    sv = load_survey(db, w.id).dropna(subset=["md", "inc"]).sort_values("md").drop_duplicates("md").reset_index(drop=True)
    sv = sv.apply(pd.to_numeric, errors="coerce").astype(float)
    computed = False
    if len(sv) >= 2 and sv["azi"].notna().all() and (sv["dls"].iloc[1:].isna().any() or sv["tvd"].isna().any()):
        tvd, dls = min_curvature(sv["md"], sv["inc"], sv["azi"], float(sv["tvd"].iloc[0]) if pd.notna(sv["tvd"].iloc[0]) else None)
        sv["tvd"] = sv["tvd"].fillna(pd.Series(tvd))
        sv["dls"] = sv["dls"].fillna(pd.Series(dls))
        computed = True
    sects = [{"from_md": s.get("from_md"), "hole_size": s.get("hole_size"), "shoe_md": s.get("shoe_md")} for s in (w.sections or [])]
    r = lambda v, k=2: None if pd.isna(v) else round(float(v), k)
    return {"well": w.name, "n": int(len(sv)), "dls_computed": computed, "shoe_md": w.shoe_md, "shoes": wbg.shoes(getattr(w, "geometry", None), w.sections, w.shoe_md), "sections": sects,
            "survey": [{"md": r(x.md, 1), "tvd": r(x.tvd, 1), "inc": r(x.inc), "azi": r(x.azi), "dls": r(x.dls)} for x in sv.itertuples()],
            "dls_max": r(sv["dls"].max()) if len(sv) else None, "inc_max": r(sv["inc"].max()) if len(sv) else None}


class TalliesIn(BaseModel):
    tallies: list[dict]


@router.get("/wells/{wid}/tallies")
def get_tallies(wid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return {"tallies": _well(db, wid).tallies or []}


@router.put("/wells/{wid}/tallies")
def put_tallies(wid: int, body: TalliesIn, db: Session = Depends(get_db), u: User = Depends(require("well_edit"))):
    w = _well(db, wid)
    try:
        rows = tly.clean(body.tallies)
    except ValueError as e:
        raise HTTPException(400, f"Tally: {e}") from None
    w.tallies = rows or None
    audit(db, u.username, "well_tallies", f"{w.name}: " + ("; ".join(f"{t['name']} ({len(t['components'])} komponen)" for t in rows) or "dihapus"))
    db.commit()
    return {"tallies": rows}


@router.post("/wells/{wid}/tallies/parse")
async def parse_tally_file(wid: int, file: UploadFile = File(...), db: Session = Depends(get_db), _: User = Depends(require("well_edit"))):
    """Baca file pipe / BHA / casing tally menjadi usulan (belum disimpan; ditinjau di editor lalu Simpan tally)."""
    w = _well(db, wid)
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(400, "File tally maksimal 10 MB")
    try:
        return {"tallies": tfile.parse_file(content, file.filename or "tally.xlsx", w.name)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Tally tidak terbaca: {e}") from None


SPEED_MAX_FT_MIN = 200.0
SPEED_POINTS = 2500


def run_in_speed(db: Session, wid: int, t0, t1) -> list[dict]:
    """Kecepatan pipa turun (ft/menit) dari perubahan bit depth per menit; tanpa pengeboran (bit di dasar tidak dihitung)."""
    df = load_time(db, wid, t0, t1, bucket_s=60, channels=["bit_depth", "hole_depth", "flow_in", "rpm"])
    if len(df) < 2:
        return []
    dt = df.index.to_series().diff().dt.total_seconds() / 60
    v = df["bit_depth"].diff() / dt
    off = ~((df["hole_depth"] - df["bit_depth"]) <= 2)
    ok = dt.between(0.5, 2) & (v > 1) & (v < SPEED_MAX_FT_MIN) & off
    d = df.assign(v=v, dry=(df["flow_in"].fillna(0) < 20) & (df["rpm"].fillna(0) < 2))[ok]
    if len(d) > SPEED_POINTS:
        d = d.iloc[:: len(d) // SPEED_POINTS + 1]
    return [{"t": ts.isoformat(), "md": round(float(x.bit_depth), 1), "v": round(float(x.v), 1), "dry": bool(x.dry)}
            for ts, x in zip(d.index, d.itertuples())]


@router.get("/wells/{wid}/bending")
def bending(wid: int, tally: str | None = None, t0: str | None = None, t1: str | None = None,
            db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Bending estimasi vs bit depth untuk satu tally, plus kecepatan turun di periode terpilih."""
    w = _well(db, wid)
    lo, hi = time_range(db, w.id)
    speed = []
    if lo is not None:
        b = min(_t(t1) or hi, hi)
        a = max(_t(t0) or (b - DEFAULT_SPAN), lo)
        if a < b <= a + MAX_SPAN:
            speed = run_in_speed(db, w.id, a, b)
    ts = w.tallies or []
    names = [{"name": t["name"], "since": t["since"], "note": t["note"], "kind": t.get("kind") or "drill"} for t in ts]
    i = next((k for k, t in enumerate(ts) if t["name"] == tally), None) if tally else tly.pick(ts, _t(t1) or hi)
    out = {"tallies": names, "tally": None, "profile": None, "reason": None, "speed": speed}
    if i is None:
        return {**out, "reason": "no_tally"}
    out["tally"] = ts[i]["name"]
    sv = load_survey(db, w.id)
    sv[["md", "inc", "azi"]] = sv[["md", "inc", "azi"]].apply(pd.to_numeric, errors="coerce")
    try:
        out["profile"] = tly.profile(sv, ts[i]["components"])
    except ValueError:
        out["reason"] = "no_survey"
    return out


def _shoe_label(w, shoe: float | None) -> str:
    """'9-5/8" shoe' untuk shoe yang dipakai trip ini (cocok ±50 ft), selain itu 'shoe'."""
    if shoe is None:
        return "shoe"
    near = [x for x in wbg.shoes(getattr(w, "geometry", None), getattr(w, "sections", None), w.shoe_md) if abs(x["md"] - shoe) <= wbg.SHOE_TOL_FT and x["od"]]
    return near[0]["label"] if near else "shoe"


# ---- klien 24 Des: kurva acuan T&D (Excel SLB / Halliburton / WellPlan) di grafik hookload vs depth ----
TND_OPS = ("TOH", "TIH", "ROB")
TND_MAX_PER_WELL = 50


def _tnd_out(r: TndRef) -> dict:
    return {"id": r.id, "name": r.name, "fmt": r.fmt, "hole_size": r.hole_size, "meta": r.meta or {}, "curves": r.curves or [],
            "offsets": {k: float((r.offsets or {}).get(k) or 0.0) for k in TND_OPS}, "created_by": r.created_by,
            "created_at": r.created_at.isoformat() if r.created_at else None}


def _tnd(db: Session, wid: int, rid: int) -> TndRef:
    r = db.get(TndRef, rid)
    if r is None or r.well_id != wid:
        raise HTTPException(404, "Acuan T&D tidak ditemukan")
    return r


@router.get("/wells/{wid}/tnd")
def list_tnd(wid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    w = _well(db, wid)
    rows = db.scalars(select(TndRef).where(TndRef.well_id == w.id).order_by(TndRef.id.desc())).all()
    return {"items": [_tnd_out(r) for r in rows]}


@router.post("/wells/{wid}/tnd")
async def upload_tnd(wid: int, file: UploadFile = File(...), db: Session = Depends(get_db), u: User = Depends(require("well_edit"))):
    """Baca Excel T&D dan simpan sebagai acuan sumur ini. Offset awal = baris Calibrate WellPlan (bila ada), selain itu 0."""
    w = _well(db, wid)
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(400, "File T&D maksimal 10 MB")
    n = len(db.scalars(select(TndRef.id).where(TndRef.well_id == w.id)).all())
    if n >= TND_MAX_PER_WELL:
        raise HTTPException(400, f"Maksimal {TND_MAX_PER_WELL} acuan T&D per sumur; hapus yang lama dulu")
    name = (file.filename or "tnd.xlsx").rsplit("/", 1)[-1][:200]
    try:
        p = tnd_excel.parse(content, name)
    except ValueError as e:
        raise HTTPException(400, f"T&D tidak terbaca: {e}") from None
    r = TndRef(well_id=w.id, name=name, fmt=p["fmt"] or "", hole_size=p["hole_size"], curves=p["curves"],
               meta={"well": p["well"], "calibrate": p["calibrate"], "md_min": p["md_min"], "md_max": p["md_max"]},
               offsets={k: float(p["calibrate"].get(k, 0.0)) for k in TND_OPS}, created_by=u.username)
    db.add(r)
    nm = sum(1 for c in p["curves"] if c["kind"] == "model")
    audit(db, u.username, "tnd_upload", f"{w.name}: {name} ({nm} kurva model, {len(p['curves']) - nm} data aktual)")
    db.commit()
    db.refresh(r)
    return _tnd_out(r)


class TripRefIn(BaseModel):
    dir: str
    start: str
    end: str | None = None
    name: str = ""
    points: list[list[float]]


def trip_ref_curve(body: TripRefIn) -> tuple[dict, dict]:
    """Klien 25 Des: garis pick-up (TOH) / slack-off (TIH) satu trip hasil Paningal disimpan sebagai acuan (road map) trip
    berikutnya. Titik = [MD ft, hookload klb] per stand (median bergulir), diurutkan MD; nilai di luar rentang wajar ditolak."""
    d = body.dir.upper()
    if d not in ("TOH", "TIH"):
        raise HTTPException(400, "Arah trip harus TOH atau TIH")
    if _t(body.start) is None:
        raise HTTPException(400, "Jam mulai trip tidak valid")
    pts = sorted({round(float(p[0]), 1): round(float(p[1]), 2) for p in body.points
                  if len(p) == 2 and all(isinstance(v, (int, float)) and v == v for v in p)
                  and 0 <= p[0] <= tnd_excel.MD_MAX and 0 <= p[1] <= tnd_excel.KLB_MAX}.items())
    if len(pts) < 2:
        raise HTTPException(400, "Garis trip minimal 2 stand dengan hookload")
    if len(pts) > 5000:
        raise HTTPException(400, "Garis trip maksimal 5.000 titik")
    name = (body.name or f"{d} {body.start[:16]}").strip()[:200]
    curve = {"kind": "ref", "op": d, "ff": None, "ff_csg": None, "label": name, "pts": [list(x) for x in pts]}
    meta = {"kind": "trip", "dir": d, "start": _t(body.start).isoformat(), "end": _t(body.end).isoformat() if body.end and _t(body.end) else None,
            "md_min": pts[0][0], "md_max": pts[-1][0], "n": len(pts)}
    return curve, meta


@router.post("/wells/{wid}/tnd/trip")
def save_trip_ref(wid: int, body: TripRefIn, db: Session = Depends(get_db), u: User = Depends(require("well_edit"))):
    """Simpan garis trip Paningal sebagai acuan. Trip yang sama (arah + jam mulai) disimpan ulang = diganti."""
    w = _well(db, wid)
    curve, meta = trip_ref_curve(body)
    old = [r for r in db.scalars(select(TndRef).where(TndRef.well_id == w.id, TndRef.fmt == "paningal")).all()
           if (r.meta or {}).get("dir") == meta["dir"] and (r.meta or {}).get("start") == meta["start"]]
    if old:
        r = old[0]
        r.name, r.curves, r.meta = curve["label"], [curve], meta
    else:
        n = len(db.scalars(select(TndRef.id).where(TndRef.well_id == w.id)).all())
        if n >= TND_MAX_PER_WELL:
            raise HTTPException(400, f"Maksimal {TND_MAX_PER_WELL} acuan per sumur; hapus yang lama dulu")
        r = TndRef(well_id=w.id, name=curve["label"], fmt="paningal", hole_size=None, curves=[curve], meta=meta, offsets={}, created_by=u.username)
        db.add(r)
    audit(db, u.username, "tnd_trip_ref", f"{w.name}: {curve['label']} ({meta['n']} stand{', diganti' if old else ''})")
    db.commit()
    db.refresh(r)
    return _tnd_out(r)


class TndIn(BaseModel):
    offsets: dict


@router.put("/wells/{wid}/tnd/{rid}")
def put_tnd(wid: int, rid: int, body: TndIn, db: Session = Depends(get_db), u: User = Depends(require("well_edit"))):
    w = _well(db, wid)
    r = _tnd(db, w.id, rid)
    off = {}
    for k in TND_OPS:
        v = body.offsets.get(k)
        off[k] = 0.0 if v in (None, "") else _num(v, -100, 100, f"Offset {k}")
    r.offsets = off
    audit(db, u.username, "tnd_offset", f"{w.name}: {r.name} " + ", ".join(f"{k} {v:+g}" for k, v in off.items()))
    db.commit()
    return _tnd_out(r)


@router.delete("/wells/{wid}/tnd/{rid}")
def delete_tnd(wid: int, rid: int, db: Session = Depends(get_db), u: User = Depends(require("well_edit"))):
    w = _well(db, wid)
    r = _tnd(db, w.id, rid)
    audit(db, u.username, "tnd_delete", f"{w.name}: {r.name}")
    db.delete(r)
    db.commit()
    return {"ok": True}
