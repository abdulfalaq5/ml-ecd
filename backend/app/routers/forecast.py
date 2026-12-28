"""Ramalan ECD berbasis rencana + uji coba (halaman 'Ramalan ECD'). Hanya menghitung, tidak mengubah data."""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core import fc_validate as fv
from ..core import forecast as fc
from ..core import hydraulics as hy
from ..core import sections as sec
from ..core import tally as tly
from ..core.alerts import thresholds
from ..core.analysis import f
from ..core.data import active_ppfg, load_mw, load_survey, load_time, time_range
from ..config import get_settings
from ..core.features import add_features
from ..db import get_db
from ..ml.pipeline import _load, active_model, predict_frame
from sqlalchemy import select

from ..models import ForecastSnapshot, PPFGVersion, User, Well
from ..security import current_user
from .monitor import _model_out, _t, _well

router = APIRouter(prefix="/api/wells", tags=["forecast"])
WARMUP = timedelta(hours=72)        # riwayat sebelum jam mulai: hole depth tercapai (tahan glitch), acuan, sambungan
MAX_HOURS = 48
HIST_SHOW = timedelta(hours=3)


def _frame(db: Session, w: Well, t0, t1) -> pd.DataFrame:
    df = load_time(db, w.id, t0, t1, bucket_s=30)
    if df.empty:
        return df
    return add_features(df, load_mw(db, w.id), load_survey(db, w.id), w.sections)


def _predictor(db: Session):
    rec = active_model(db)
    return rec, fc.predictor_from_artifact(_load(rec) if rec else None)


def _cut(db: Session, w: Well, t_cut: str | None):
    lo, hi = time_range(db, w.id)
    if lo is None:
        raise HTTPException(404, "Sumur belum punya data waktu (Rec 01)")
    c = _t(t_cut) if t_cut else hi
    if c < lo or c > hi:
        raise HTTPException(400, "Jam mulai di luar rentang data sumur")
    return lo, hi, pd.Timestamp(c)


def _series(df: pd.DataFrame, cols: list[str]) -> dict:
    out = {"t": [t.isoformat() for t in df.index]}
    for c in cols:
        if c in df:
            out[c] = [f(x, 3) for x in df[c]]
    return out


@router.get("/{wid}/forecast/init")
def init(wid: int, t_cut: str | None = None, hours: float = 6, db: Session = Depends(get_db),
         _: User = Depends(current_user)):
    """Kondisi acuan di jam mulai + rencana awal. Bila sesudah jam mulai ada data, rencana awal = rencana kasar dari
    data yang sebenarnya terjadi (uji coba); bila tidak, 'lanjut bor dengan parameter acuan'."""
    w = _well(db, wid)
    hours = min(max(hours, 0.5), MAX_HOURS)
    lo, hi, c = _cut(db, w, t_cut)
    rec, pred = _predictor(db)
    df = _frame(db, w, c - WARMUP, min(c + timedelta(hours=hours), hi))
    hist = df[df.index <= c]
    try:
        ref = fc.reference(hist, pred)
    except ValueError as e:
        raise HTTPException(400, str(e))
    actual = df[df.index > c]
    has_actual = len(actual) >= 60
    if has_actual:
        plan = fc.plan_from_actual(actual)
        src = "data aktual sesudah jam mulai (rencana kasar per jam)"
    else:
        plan = fc.hold_plan(ref, hours)
        src = "parameter acuan 1 jam terakhir"
    cs = fc.connection_stats(hist)
    sect = sec.section_at(w.sections, ref.hole_md, c)
    ver, ppfg = active_ppfg(db, w.id)
    versions = [{"id": v.id, "version": v.version, "status": v.status} for v in
                db.scalars(select(PPFGVersion).where(PPFGVersion.well_id == w.id).order_by(PPFGVersion.version.desc()))]
    return {"well": w.name, "data_start": lo.isoformat(), "data_end": hi.isoformat(), "t_cut": c.isoformat(),
            "reference": ref.public(), "plan": plan, "plan_source": src, "has_actual": has_actual,
            "connections": cs or {"every_ft": fc.DEFAULT_CFG["every_ft"], "off_min": fc.DEFAULT_CFG["off_min"], "n": 0},
            "connections_from_data": bool(cs), "ppfg": {"id": ver.id, "version": ver.version, "status": ver.status} if ver else None,
            "ppfg_versions": versions,
            "shoe_md": (sect or {}).get("shoe_md") or w.shoe_md, "model": _model_out(rec),
            "section": sect, "n_sections": len(w.sections or []),
            "cfg": {k: fc.DEFAULT_CFG[k] for k in ("flow_exp", "rpm_k", "hole_size", "transport", "cut_tau_min")},
            "casing_id_default": {str(k): v for k, v in hy.CASING_ID_FOR_HOLE.items()}}


class Segment(BaseModel):
    op: str = "drill"
    hours: float | None = Field(None, gt=0, le=MAX_HOURS)
    to_md: float | None = Field(None, gt=0)
    flow: float | None = Field(None, ge=0, le=3000)
    rpm: float | None = Field(None, ge=0, le=400)
    wob: float | None = Field(None, ge=0, le=200)
    rop: float | None = Field(None, ge=0, le=1000)
    mw: float | None = Field(None, ge=6, le=20)


class ForecastIn(BaseModel):
    t_cut: str | None = None
    plan: list[Segment] = Field(min_length=1, max_length=48)
    connections: bool = True
    every_ft: float | None = Field(None, gt=5, le=200)
    off_min: float | None = Field(None, gt=0, le=60)
    hole_size: float | None = Field(None, gt=3, le=36)
    flow_exp: float | None = Field(None, ge=0, le=2)
    preset: str | None = None                             # preset string katalog (default: dari data section / otomatis)
    pv: float | None = Field(None, gt=0, le=150)          # cP — hidraulika aktif bila PV & YP diisi
    yp: float | None = Field(None, gt=0, le=150)          # lbf/100 ft²
    casing_id: float | None = Field(None, gt=3, le=30)
    base: str | None = Field(None, pattern="^(ml|hyd)$")
    reveal: bool = False            # tampilkan data asli sesudah jam mulai (uji coba)
    ppfg_version: int | None = None  # versi PPFG tertentu (mis. draft untuk uji coba); default: approved terbaru


@router.post("/{wid}/forecast")
def run(wid: int, body: ForecastIn, db: Session = Depends(get_db), u: User = Depends(current_user)):
    w = _well(db, wid)
    out = run_forecast(db, w, body)
    _snapshot(db, w, body, out, u.username)
    return out


def _snapshot(db: Session, w: Well, body: ForecastIn, out: dict, user: str) -> None:
    """Klien 19 Des: simpan forecast yang dijalankan (dinilai nanti dengan PWD aktual). Gagal simpan tidak menggagalkan
    forecast. Forecast sama (jam mulai, rencana, model) dalam 10 menit tidak disimpan dua kali."""
    try:
        tl = out["timeline"]
        if not tl.get("t"):
            return
        c = pd.Timestamp(out["t_cut"])
        _lo, hi = time_range(db, w.id)
        plan = [s.model_dump(exclude_none=True) for s in body.plan]
        model = (out.get("model") or {}).get("name") or ""
        recent = db.scalars(select(ForecastSnapshot).where(ForecastSnapshot.well_id == w.id, ForecastSnapshot.t_cut == c.to_pydatetime())
                            .order_by(ForecastSnapshot.id.desc())).first()
        if recent and recent.plan == plan and recent.model == model:
            return
        h = (pd.Timestamp(tl["t"][-1]) - c).total_seconds() / 3600
        db.add(ForecastSnapshot(well_id=w.id, t_cut=c.to_pydatetime(), horizon_h=round(h, 2),
                                retro=bool(hi is not None and c < pd.Timestamp(hi) - pd.Timedelta(minutes=10)), model=model, plan=plan,
                                series={"t": tl["t"], "ecd": tl.get("ecd_circ_all") or tl.get("ecd")},
                                ecd_last=(out.get("ecd_last") or {}).get("ppg"), created_by=user))
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


# ------------------------------------------------------------------ validasi forecast (lookback), klien 19 Des
_VAL_CACHE: dict = {}


def _validate_well(db: Session, w: Well, step_h: float, horizon_h: float) -> dict | None:
    """Uji bergulir satu sumur (cache per sumur + model + data terakhir + langkah)."""
    lo, hi = time_range(db, w.id)
    if lo is None:
        return None
    rec, pred = _predictor(db)
    key = (w.id, rec.id if rec else None, pd.Timestamp(hi).isoformat(), step_h, horizon_h)
    if key in _VAL_CACHE:
        return _VAL_CACHE[key]
    df = _frame(db, w, lo, hi)
    if df.empty or "ecd" not in df or df["ecd"].notna().sum() < 100:
        _VAL_CACHE[key] = None
        return None
    survey = load_survey(db, w.id)
    res = fv.rolling(df, pred, survey, lambda hist, t: _setup(w, hist, t, {}, strict=False)[::2], step_h=step_h, horizon_h=horizon_h)
    res["well"], res["well_id"] = w.name, w.id
    res["data"] = {"start": pd.Timestamp(lo).isoformat(), "end": pd.Timestamp(hi).isoformat()}
    _VAL_CACHE[key] = res
    return res


def _pub(res: dict, tol: float = fv.TOL, target: float = fv.TARGET) -> dict:
    """Ringkasan publik; metrik dihitung ulang dari pasangan error (toleransi / target bisa diubah tanpa uji ulang)."""
    return {**{k: v for k, v in res.items() if k != "scenarios"},
            "scenarios": {k: fv.summarize(v["_e"], tol, target) for k, v in res["scenarios"].items()}}


def _snapshots(db: Session, w: Well, horizon_h: float, tol: float = fv.TOL, target: float = fv.TARGET) -> dict:
    """Nilai snapshot yang belum lengkap; hasil: daftar + metrik gabungan per horizon (real-time & uji coba)."""
    snaps = db.scalars(select(ForecastSnapshot).where(ForecastSnapshot.well_id == w.id).order_by(ForecastSnapshot.t_cut.desc()).limit(300)).all()
    _lo, hi = time_range(db, w.id)
    todo = [x for x in snaps if not (x.score or {}).get("complete")]
    parts: dict = {"live": [], "retro": []}
    if todo:
        a = min(pd.Timestamp(x.t_cut) for x in todo)
        b = max(pd.Timestamp(x.t_cut) for x in todo) + pd.Timedelta(hours=horizon_h)
        raw = load_time(db, w.id, (a - pd.Timedelta(hours=1)).to_pydatetime(), min(b, pd.Timestamp(hi)).to_pydatetime(), bucket_s=30,
                        channels=["ecd", "flow_in"])
        y = fv.valid_pwd(raw.assign(ecd_stale=fc.stale_ecd_mask(raw))) if len(raw) else pd.Series(dtype=float)
        for x in todo:
            c = pd.Timestamp(x.t_cut)
            last = x.ecd_last
            if last is None:
                yb = y[y.index <= c].dropna()
                last = float(yb.iloc[-1]) if len(yb) else None
            sc = fv.score_snapshot(x.series, c, y, last, min(x.horizon_h, horizon_h))
            if sc is None:
                continue
            e = sc.pop("_e")
            sc["complete"] = bool(hi is not None and pd.Timestamp(hi) >= c + pd.Timedelta(hours=min(x.horizon_h, horizon_h)))
            sc["pairs"] = {"lead": [round(v, 1) for v in e["lead"]], "y": [round(v, 3) for v in e["y"]], "p": [round(v, 3) for v in e["p"]],
                           "persist": round(float(e["persist"].iloc[0]), 3)}
            x.score = sc
        db.commit()
    rows = []
    for x in snaps:
        s_ = x.score or {}
        if s_.get("pairs"):
            pr = s_["pairs"]
            parts["retro" if x.retro else "live"].append(pd.DataFrame({"lead": pr["lead"], "y": pr["y"], "p": pr["p"], "persist": pr["persist"], "cut": x.id}))
        rows.append({"id": x.id, "t_cut": pd.Timestamp(x.t_cut).isoformat(), "horizon_h": x.horizon_h, "retro": x.retro, "model": x.model,
                     "created_by": x.created_by, "created_at": x.created_at.isoformat() if x.created_at else None,
                     "mae": s_.get("mae"), "mae_persist": s_.get("mae_persist"), "covered_min": s_.get("covered_min"), "complete": s_.get("complete")})
    return {"n": len(snaps), "list": rows[:100], "live": fv.combine(parts["live"], tol, target), "retro": fv.combine(parts["retro"], tol, target),
            "n_live": sum(1 for x in snaps if not x.retro), "n_scored": sum(1 for x in snaps if (x.score or {}).get("pairs"))}


@router.get("/{wid}/forecast/validation")
def validation(wid: int, step_h: float = 1.0, horizon_h: float = 4.0, tol: float = fv.TOL, target: float = fv.TARGET,
               db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Validasi forecast lookback satu sumur: uji bergulir (parameter aktual vs ditahan) + snapshot pengguna."""
    w = _well(db, wid)
    step_h, horizon_h = min(max(step_h, 0.5), 12), min(max(horizon_h, 1), 8)
    tol, target = min(max(tol, 0.01), 1.0), min(max(target, 0.5), 0.99)
    res = _validate_well(db, w, step_h, horizon_h)
    rec, _p = _predictor(db)
    return {"well": w.name, "model": _model_out(rec), "in_training": bool(rec and w.name in (rec.train_wells or [])),
            "rolling": _pub(res, tol, target) if res else None, "snapshots": _snapshots(db, w, horizon_h, tol, target),
            "tol": tol, "target": target, "tols": list(fv.TOLS), "pwd_offset_ft": _pwd_offset(w)}


@router.get("/{wid}/forecast/snapshots/{sid}")
def snapshot_detail(wid: int, sid: int, tol: float = fv.TOL, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Klien 20 Des: grafik satu snapshot forecast vs PWD aktual (untuk laporan; seluruh panjang ramalan)."""
    w = _well(db, wid)
    x = db.get(ForecastSnapshot, sid)
    if x is None or x.well_id != w.id:
        raise HTTPException(404, "Snapshot tidak ditemukan")
    tol = min(max(tol, 0.01), 1.0)
    c = pd.Timestamp(x.t_cut)
    ts = pd.to_datetime((x.series or {}).get("t") or [], utc=True)
    _lo, hi = time_range(db, w.id)
    end = max(ts.max(), c) if len(ts) else c + pd.Timedelta(hours=x.horizon_h or 4)
    if hi is not None:
        end = min(end, pd.Timestamp(hi))
    raw = load_time(db, w.id, (c - pd.Timedelta(hours=1)).to_pydatetime(), max(end, c).to_pydatetime(), bucket_s=30, channels=["ecd", "flow_in"])
    y = fv.valid_pwd(raw.assign(ecd_stale=fc.stale_ecd_mask(raw))) if len(raw) else pd.Series(dtype=float)
    last = x.ecd_last
    if last is None:
        yb = y[y.index <= c].dropna()
        last = float(yb.iloc[-1]) if len(yb) else None
    return {"id": x.id, "well": w.name, "t_cut": c.isoformat(), "horizon_h": x.horizon_h, "retro": x.retro, "model": x.model,
            "plan": x.plan, "created_by": x.created_by, "created_at": x.created_at.isoformat() if x.created_at else None,
            "data_end": pd.Timestamp(hi).isoformat() if hi is not None else None, "tol": tol,
            **fv.snapshot_compare(x.series, c, y, last, tol)}


def _pwd_offset(w: Well) -> dict:
    secs = [s for s in (w.sections or []) if s.get("pwd_offset_ft") is not None]
    return {"default": float(get_settings().pwd_offset_ft), "sections": [{"hole_size": s.get("hole_size"), "ft": s["pwd_offset_ft"]} for s in secs]}


_ALL_JOBS: dict = {}


def _all_job(key: tuple, step_h: float, horizon_h: float) -> None:
    """Latar belakang: uji bergulir semua sumur ber-PWD (±7 menit untuk 33 sumur, langkah 2 jam)."""
    from ..db import SessionLocal  # noqa: PLC0415
    job = _ALL_JOBS[key]
    db = SessionLocal()
    try:
        rec, _p = _predictor(db)
        train = set((rec.train_wells or []) if rec else [])
        wells = db.scalars(select(Well).order_by(Well.name)).all()
        job["total"] = len(wells)
        per, parts, unseen = [], {"model": [], "actual": [], "hold": []}, {"model": [], "actual": [], "hold": []}
        for k, w in enumerate(wells):
            job["done"], job["current"] = k, w.name
            try:
                res = _validate_well(db, w, step_h, horizon_h)
            except Exception:  # noqa: BLE001
                db.rollback()
                res = None
            if not res or not res["n_cuts"]:
                continue
            for sc in parts:
                e = res["scenarios"][sc]["_e"]
                e = e.assign(cut=e["cut"].astype(str) + f"@{w.id}") if len(e) else e     # jam potong unik antar-sumur
                parts[sc].append(e)
                if w.name not in train:
                    unseen[sc].append(e)
            per.append({"well_id": w.id, "well": w.name, "n_cuts": res["n_cuts"], "in_training": w.name in train,
                        "_e": {sc: res["scenarios"][sc]["_e"] for sc in parts}})
        job["_raw"] = {"per": per, "parts": parts, "unseen": unseen}
        job["result"] = {"model": _model_out(rec), "train_wells": sorted(train), "step_h": step_h, "horizon_h": horizon_h,
                         "finished": pd.Timestamp.now(tz="UTC").isoformat()}
        job["state"], job["done"] = "done", job["total"]
    except Exception as e:  # noqa: BLE001
        job["state"], job["error"] = "error", str(e)[:300]
    finally:
        db.close()


@router.get("/forecast/validation/all")
def validation_all(step_h: float = 2.0, horizon_h: float = 4.0, start: bool = False, tol: float = fv.TOL, target: float = fv.TARGET,
                   db: Session = Depends(get_db),
                   _: User = Depends(current_user)):
    """Gabungan semua sumur ber-PWD (pasangan error digabung, bukan rata-rata metrik) + gabungan sumur yang tidak ikut
    data latih model. Dihitung di latar belakang (start=1); panggil ulang untuk progres / hasil."""
    import threading  # noqa: PLC0415
    step_h, horizon_h = min(max(step_h, 0.5), 12), min(max(horizon_h, 1), 8)
    rec, _p = _predictor(db)
    key = (rec.id if rec else None, step_h, horizon_h)
    job = _ALL_JOBS.get(key)
    if start and (job is None or job["state"] in ("done", "error")):
        job = _ALL_JOBS[key] = {"state": "running", "done": 0, "total": 0, "current": None, "result": (job or {}).get("result"), "_raw": (job or {}).get("_raw"),
                                "started": pd.Timestamp.now(tz="UTC").isoformat()}
        threading.Thread(target=_all_job, args=(key, step_h, horizon_h), daemon=True).start()
    if job is None:
        return {"state": "idle"}
    tol, target = min(max(tol, 0.01), 1.0), min(max(target, 0.5), 0.99)
    out = {k: v for k, v in job.items() if k != "_raw"}
    raw = job.get("_raw")
    if raw and out.get("result"):        # metrik dihitung dari pasangan error dengan toleransi / target yang diminta
        wells = []
        for w in raw["per"]:
            sm = {sc: fv.summarize(e, tol, target) for sc, e in w["_e"].items()}
            wells.append({k: v for k, v in w.items() if k != "_e"} | {f"{sc}_reliable_min": v["reliable_min"] for sc, v in sm.items()}
                         | {f"{sc}_beat_min": v["beat_min"] for sc, v in sm.items()} | {f"{sc}_rows": v["rows"] for sc, v in sm.items()})
        out["result"] = {**out["result"], "wells": wells, "tol": tol, "target": target, "tols": list(fv.TOLS),
                         "combined": {sc: fv.combine(v, tol, target) for sc, v in raw["parts"].items()},
                         "combined_unseen": {sc: fv.combine(v, tol, target) for sc, v in raw["unseen"].items()}}
    return out


def _spp_last(hist: pd.DataFrame) -> dict | None:
    """SPP aktual terakhir saat pompa hidup (median 10 menit). Bukan ramalan: rugi tekanan pipa + bit belum dihitung."""
    p = hist[(hist["flow_in"] > 50) & (hist["spp"] > 50)] if len(hist) and "spp" in hist else hist.iloc[0:0]
    if p.empty:
        return None
    p = p[p.index >= p.index[-1] - pd.Timedelta(minutes=10)]
    return {"psi": f(p["spp"].median(), 0), "flow": f(p["flow_in"].median(), 0), "t": p.index[-1].isoformat()}


def _ecd_last(h: pd.DataFrame) -> dict | None:
    """ECD aktual (PWD) terakhir saat pompa hidup: median 10 menit terakhir yang punya nilai tidak beku."""
    e = h["ecd_ok"].where(h["flow_in"] > 50).dropna()
    if e.empty:
        return None
    t = e.index[-1]
    md = h.loc[:t, "bit_depth"].dropna()
    return {"ppg": f(e[e.index >= t - pd.Timedelta(minutes=10)].median(), 2), "t": t.isoformat(), "md": f(md.iloc[-1], 0) if len(md) else None}


def _setup(w: Well, hist: pd.DataFrame, c, cfg: dict, strict: bool = True) -> tuple[dict, dict | None, float | None]:
    """Isian dari data section di jam mulai + string (tally / katalog); dipakai forecast dan validasi lookback."""
    cfg = dict(cfg)
    # data section aktif di jam mulai mengisi yang tidak dikirim form (ukuran lubang, casing, string, PV/YP, shoe)
    hcol = "hole_reached" if "hole_reached" in hist else "hole_depth"
    sect = sec.section_at(w.sections, float(hist[hcol].dropna().iloc[-1]) if len(hist) and hist[hcol].notna().any() else None, c)
    if sect:
        for k_cfg, k_sec in (("hole_size", "hole_size"), ("casing_id", "casing_id"), ("preset", "preset"), ("pv", "pv"), ("yp", "yp")):
            if k_cfg not in cfg and sect.get(k_sec) is not None:
                cfg[k_cfg] = sect[k_sec]
    shoe = (sect or {}).get("shoe_md") or w.shoe_md
    if "preset" not in cfg:     # string section "otomatis": tally sumur dengan bit yang cocok didahulukan dari katalog
        auto = tly.for_hole(w.tallies, cfg.get("hole_size"), c)
        if auto:
            cfg["preset"] = hy.TALLY_PREFIX + auto["name"]
    if str(cfg.get("preset") or "").startswith(hy.TALLY_PREFIX):
        tl_ = tly.by_name(w.tallies, cfg["preset"][len(hy.TALLY_PREFIX):])
        if not tl_:
            raise (HTTPException(400, f"Tally '{cfg['preset'][len(hy.TALLY_PREFIX):]}' tidak ada di sumur ini") if strict else ValueError(f"Tally '{cfg['preset'][len(hy.TALLY_PREFIX):]}' tidak ada di sumur ini"))
        try:
            cfg["_string"] = hy.string_from_tally(tl_)
        except ValueError as e:
            raise (HTTPException(400, str(e)) if strict else ValueError(str(e))) from None
    elif "preset" in cfg and cfg["preset"] not in hy.bd.load_catalog()["presets"]:
        raise (HTTPException(400, f"Preset string '{cfg['preset']}' tidak ada di katalog") if strict else ValueError(f"Preset string '{cfg['preset']}' tidak ada di katalog"))
    return cfg, sect, shoe


def run_forecast(db: Session, w: Well, body: ForecastIn) -> dict:
    """Hitung ramalan; dipakai halaman ECD Forecast dan laporannya (angka di laporan = angka di layar)."""
    lo, hi, c = _cut(db, w, body.t_cut)
    plan = [s.model_dump(exclude_none=True) for s in body.plan]
    total_h = sum(s.get("hours") or 0 for s in plan)
    cfg = {k: v for k, v in (("every_ft", body.every_ft), ("off_min", body.off_min), ("hole_size", body.hole_size),
                             ("flow_exp", body.flow_exp), ("pv", body.pv), ("yp", body.yp), ("casing_id", body.casing_id),
                             ("base", body.base), ("preset", body.preset)) if v is not None}
    rec, pred = _predictor(db)
    df = _frame(db, w, c - WARMUP, min(c + timedelta(hours=max(total_h, 1) + 12), hi))
    hist = df[df.index <= c]
    hcol = "hole_reached" if "hole_reached" in hist else "hole_depth"
    cfg, sect, shoe = _setup(w, hist, c, cfg)
    ver, ppfg = active_ppfg(db, w.id, body.ppfg_version)
    if ver is not None and ver.well_id != w.id:
        raise HTTPException(400, "Versi PPFG bukan milik sumur ini")
    try:
        res = fc.forecast(hist, plan, pred, load_survey(db, w.id), ppfg, shoe, thresholds(db), cfg,
                          connections=body.connections, both=True)
    except ValueError as e:
        raise HTTPException(400, str(e))
    tl = res["timeline"]
    if (tl.index[-1] - c) > timedelta(hours=MAX_HOURS):
        raise HTTPException(400, f"Rencana lebih dari {MAX_HOURS} jam")
    # offset sensor PWD (klien 17 Des, BEKA 0259: 109 ft): isian section → tally BHA section ini → default sistem
    off_src, off = "default", float(get_settings().pwd_offset_ft)
    if (sect or {}).get("pwd_offset_ft") is not None:
        off_src, off = "section", float(sect["pwd_offset_ft"])
    else:
        tb_ = tly.for_hole(w.tallies, cfg.get("hole_size"), c)
        if tb_ and tly.pwd_offset(tb_) is not None:
            off_src, off = f"tally {tb_.get('name', '')}".strip(), float(tly.pwd_offset(tb_))
    real_shoe = shoe if shoe is not None and shoe < tl["hole_depth"].max() else None      # shoe section berikutnya belum ada
    cols = ["op", "pumps", "bit_depth", "hole_depth", "flow", "rpm", "wob", "rop", "mw", "ecd", "ecd_circ", "ecd_circ_all",
            "esd", "ecd_line", "fg_bit", "fg_md", "lower_bit", "fg_oh", "lower_oh", "lower_md", "ecd_p10", "ecd_p90", "tvd_bit", "margin", "margin_fg", "margin_pp", "margin_kind", "level", "d_flow", "d_rpm", "d_cut"]
    # ECD virtual sebelum jam mulai = yang tampil di Live Monitor (terkalibrasi ke PWD terakhir, kausal)
    h = hist.assign(ecd_v=predict_frame(rec, hist)["ecd_pred"], ecd_ok=hist["ecd"].where(hist["ecd"].between(7, 20) & ~hist["ecd_stale"]))
    h = h[h.index >= c - HIST_SHOW]
    out = {"t_cut": c.isoformat(), "reference": res["reference"], "warnings": res["warnings"], "summary": res["summary"],
           "summary_continuous": res.get("summary_continuous"),
           "timeline": _series(tl, cols), "continuous": _series(res["continuous"], ["ecd_circ", "bit_depth"]) if "continuous" in res else None,
           "history": _series(h.assign(hole_depth=h[hcol]),
                              ["ecd_ok", "ecd_v", "ecd", "mw", "bit_depth", "hole_depth", "flow_in", "spp", "rpm", "wob", "rop"]),
           "ppfg": {"id": ver.id, "version": ver.version, "status": ver.status} if ver else None, "model": _model_out(rec),
           "cfg": {k: res["cfg"][k] for k in ("every_ft", "off_min", "flow_exp", "rpm_k", "hole_size", "transport")},
           "hydraulics": res.get("hydraulics"), "section": sect,
           "has_actual": bool((df.index > c).sum() >= 60), "actual": None, "metrics": None,
           "regression": None, "hourly": fc.hourly_table(tl),
           "window": fc.window_table(tl, ppfg, real_shoe), "profile": fc.window_profile(ppfg, real_shoe, tl), "spp_last": _spp_last(hist), "ecd_last": _ecd_last(h),
           "pwd_offset": {"ft": round(off, 1), "source": off_src},
           # klien 20 Des: ECD terukur sepanjang section (median per 10 ft di kedalaman sensor) untuk mud weight window
           # klien 25 Des: FG min di depan bit akhir rencana (≤ 1.000 ft)
           "fg_ahead": fc.fg_ahead(ppfg, float(tl["bit_depth"].iloc[-1])),
           "pwd_depth": fc.pwd_by_depth(hist, off, (sect or {}).get("from_md") if (sect or {}).get("from_md") is not None else real_shoe, hole_col=hcol)}
    if body.reveal and out["has_actual"]:
        a = df[(df.index > c) & (df.index <= tl.index[-1])]
        ok = a["ecd"].between(7, 20) & ~a["ecd_stale"] & (a["flow_in"] > 50)
        a = a.assign(ecd_ok=a["ecd"].where(ok))
        out["actual"] = _series(a, ["ecd_ok", "ecd", "mw", "bit_depth", "hole_depth", "flow_in", "spp", "rpm", "wob"])
        y = a["ecd_ok"].dropna()
        hv = h["ecd"].where(h["ecd"].between(7, 20) & ~h["ecd_stale"]).dropna()
        if len(y) >= 10 and len(hv):
            p = tl["ecd_circ_all"].reindex(y.index, method="nearest", tolerance=pd.Timedelta(seconds=30))
            m = p.notna()
            last = float(hv.iloc[-1])
            out["metrics"] = {
                "n": int(m.sum()), "mae": f((p[m] - y[m]).abs().mean(), 3), "mae_persist": f((y - last).abs().mean(), 3),
                "ecd_last": f(last), "ecd_max_actual": f(y.max()), "ecd_max_fc": f(p[m].max()) if m.any() else None,
                "t_max_actual": y.idxmax().isoformat(), "bias": f((p[m] - y[m]).mean(), 3),
                "md_end_actual": f(a["hole_depth"].max(), 0), "md_end_fc": f(tl["hole_depth"].iloc[-1], 0)}
            out["regression"] = fc.regression(y[m], p[m])
    return out
