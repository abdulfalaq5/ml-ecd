"""Casing Alert Map (persiapan RIH casing): OH log, analisa zona bahaya, dan peta tersimpan. Lihat core/casing_map.py."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core import casing_map as cm
from ..core import drilldepth as dd
from ..core import tally as tly
from ..core import wellbore as wbg
from ..core import wellplan as wpl
from ..core.casing_map import iso
from ..core.analysis import compute, f
from ..core.data import active_ppfg, apply_mw_changes, load_mw, load_survey, load_time
from ..core.features import MW_LAG_FT, hole_reached_robust
from ..db import get_db
from ..models import CasingMap, OhLog, User, Well
from ..security import audit, current_user, require

router = APIRouter(prefix="/api/wells", tags=["casing-map"])


def _well(db: Session, wid: int) -> Well:
    w = db.get(Well, wid)
    if not w:
        raise HTTPException(404, "Sumur tidak ditemukan")
    return w


def td_from(df: pd.DataFrame, min_footage_ft: float = 50.0) -> float | None:
    """TD tercapai dari data per menit (hole_depth, bit_depth, flow_in), tahan lonjakan sensor.

    Maksimum mentah salah: GW339 terbaca 9.909 ft (shifting depth 14–16 Nov) padahal TD 5.651 ft. Dasar: puncak
    hole_reached_robust (bukan nilai terakhir: bisa ter-reset saat clean-out). Filter itu kadang menolak lubang nyata sesudah
    jeda data / koreksi depth (KOTABATAK 2.126 ft, MINA-2223 4.450 ft), jadi kedalaman yang ditolak tetap diterima bila
    benar-benar dibor: ≥ 50 ft footage dengan bit di dasar & pompa hidup (lonjakan palsu GW339, BEKA-255, BEKA 00257: 10–20 ft)."""
    if df.empty or df["hole_depth"].notna().sum() == 0:
        return None
    hole, bit, flow = df["hole_depth"], df["bit_depth"], df["flow_in"]
    h = hole_reached_robust(hole, bit=bit, flow=flow).dropna()
    td = float(h.max()) if len(h) else 0.0
    drilled = hole[(hole > td + 1) & (hole < 40000) & (hole - bit).between(-5, 50) & (flow > 50)]
    bins = np.unique(np.floor(drilled / 10.0))
    for run in np.split(bins, np.flatnonzero(np.diff(bins) > 5) + 1) if len(bins) else []:
        if len(run) * 10 >= min_footage_ft:
            td = float(drilled[np.floor(drilled / 10.0) == run[-1]].max())
    return td or None


def _hole_reached(db: Session, wid: int) -> float | None:
    return td_from(load_time(db, wid, bucket_s=60, channels=["hole_depth", "bit_depth", "flow_in"]))


def current_mw(m: pd.DataFrame, td: float | None, reached: float | None) -> float | None:
    """MW terakhir: Rec 04 di TD, atau isian berbasis waktu terakhir bila MASIH berlaku. Aturan lepasnya sama dengan ECD
    (data.apply_mw_changes): BEKA-254 isian 8,7 di shoe 3.723 ft sudah digantikan Rec 04 9,3 ppg di TD 4.962 ft."""
    mw = None
    if not m.empty:
        at = m[m["md"] <= (td or 1e9)]
        mw = float((at if len(at) else m)["mw"].iloc[-1])
    ch = m.attrs.get("changes")
    if ch is None or not len(ch):
        return mw
    last = ch.sort_values("ts").iloc[-1]
    if mw is None or reached is None or pd.isna(last["hole_md"]):
        return float(last["mw"])
    i = pd.DatetimeIndex([last["ts"]])
    return float(apply_mw_changes(pd.Series([mw], index=i), ch, pd.Series([float(reached)], index=i), m, MW_LAG_FT).iloc[0])


def defaults(db: Session, w: Well) -> dict:
    """Open hole terakhir: shoe casing terdalam di atas lubang terakhir → TD; bit = ukuran lubang itu."""
    geom = w.geometry if w.geometry and w.geometry.get("holes") else wbg.from_sections(w.sections, None)
    holes = sorted((geom or {}).get("holes") or [], key=lambda h: h["start_md"])
    reached = _hole_reached(db, w.id)
    last = holes[-1] if holes else None
    # geometry WBG bisa tertinggal (mis. baru section pertama); tabel section bisa lebih baru
    secs = sorted((x for x in (w.sections or []) if x.get("from_md") is not None and x.get("hole_size")), key=lambda x: x["from_md"])
    if secs and (not last or secs[-1]["from_md"] > last["start_md"] + 1):
        last = {"start_md": float(secs[-1]["from_md"]), "end_md": None, "diameter": float(secs[-1]["hole_size"])}
    td = max(x for x in [reached or 0, (last or {}).get("end_md") or 0]) or None
    bit = last["diameter"] if last else None
    shoes = [c["shoe_md"] for c in (geom or {}).get("casings") or [] if c.get("shoe_md") is not None]
    if last:
        shoes = [s for s in shoes if s <= last["start_md"] + wbg.SHOE_TOL_FT]
    shoes += [x["shoe_md"] for x in w.sections or [] if x.get("shoe_md") is not None]
    if last:
        shoes = [s for s in shoes if s <= last["start_md"] + wbg.SHOE_TOL_FT]
    shoe = max(shoes) if shoes else (last["start_md"] if last else w.shoe_md)
    if not shoe and last and last["start_md"] > 0:   # tanpa data shoe: anggap casing di-set di awal lubang terakhir
        shoe = last["start_md"]
    mw = current_mw(load_mw(db, w.id), td, reached)
    return {"shoe": f(shoe, 0), "td": f(td, 0), "bit": bit, "casing": cm.default_casing(bit), "mw": f(mw, 2),
            "hole_reached": f(reached, 0), "rig": None}


def _drill(db: Session, wid: int, a: float, b: float) -> pd.DataFrame:
    """ROP & ECD per kedalaman dari data time-based Navita (core/drilldepth); cadangan: data depth-based Rec 01/02."""
    df = dd.profile(db, wid, a, b)
    if len(df) > 10:
        return df
    for rec in (1, 2):
        q = text("SELECT floor(md / 5) * 5 + 2.5 AS md, percentile_cont(0.5) WITHIN GROUP (ORDER BY rop) AS rop, "
                 "percentile_cont(0.5) WITHIN GROUP (ORDER BY ecd) AS ecd FROM depth_data WHERE well_id=:w AND record=:r "
                 "AND md > :a AND md <= :b AND rop > 0 AND rop < 2000 GROUP BY 1 ORDER BY 1")
        x = pd.read_sql(q, db.connection(), params={"w": wid, "r": rec, "a": a, "b": b})
        if len(x) > 10:
            return x
    return df


def _ts(x) -> pd.Timestamp | None:
    if x in (None, ""):
        return None
    t = pd.Timestamp(x)
    return t.tz_localize("Asia/Jakarta") if t.tzinfo is None else t


def windows(db: Session, w: Well, shoe: float, td: float, t_start=None, t_end=None) -> dict | None:
    """Rentang waktu Casing Map (klien 17 Des: "apa ada start time dan stop time?"). Otomatis dari kedalaman:
      bor       = pertama hole depth > shoe + 5 ft  →  pertama hole depth ≥ TD − 5 ft (TD tercapai)
      setelah TD = TD tercapai  →  sebelum section berikutnya dibor (hole depth > TD + 50 ft sambil mengebor) / data terakhir
    t_start / t_end (WIB) menimpa awal bor dan akhir rentang setelah TD. Hole depth > TD + 50 ft tanpa bor = lonjakan sensor."""
    p = {"w": w.id, "s": shoe + 5, "m": td + 50, "d": td - 5}
    t0 = db.scalar(text("SELECT min(ts) FROM ts_data WHERE well_id=:w AND record=1 AND hole_depth > :s AND hole_depth < :m"), p)
    t_last = db.scalar(text("SELECT max(ts) FROM ts_data WHERE well_id=:w AND record=1"), p)
    if not t0 or not t_last:
        return None
    t_td = db.scalar(text("SELECT min(ts) FROM ts_data WHERE well_id=:w AND record=1 AND hole_depth >= :d AND hole_depth < :m"), p)
    nxt = db.scalar(text("SELECT min(ts) FROM ts_data WHERE well_id=:w AND record=1 AND ts > :t AND hole_depth > :m AND hole_depth < :m + 5000 "
                         "AND hole_depth - bit_depth < 1 AND rop > 0 AND flow_in > 100"), {**p, "t": t_td or t0})
    auto = {"start": t0, "td": t_td, "end": nxt or t_last}
    a, e = _ts(t_start) or pd.Timestamp(t0), _ts(t_end) or pd.Timestamp(auto["end"])
    return {"auto": {k: iso(v) for k, v in auto.items()}, "start": a, "td": pd.Timestamp(t_td) if t_td else None, "end": e,
            "next_section": iso(nxt), "manual": {"start": bool(t_start), "end": bool(t_end)}}


def _runs(db: Session, wid: int, shoe: float, win: dict) -> list[dict]:
    if win["td"] is None or win["end"] <= win["td"]:
        return []
    df = pd.read_sql(text("SELECT time_bucket('5 seconds', ts) AS ts, avg(bit_depth) AS b FROM ts_data WHERE well_id=:w AND record=1 "
                          "AND ts >= :a AND ts <= :e GROUP BY 1 ORDER BY 1"), db.connection(), params={"w": wid, "a": win["td"], "e": win["end"]})
    if df.empty:
        return []
    return cm.split_runs(df.set_index(pd.to_datetime(df["ts"], utc=True))["b"], shoe)


def _detections(db: Session, w: Well, shoe: float, td: float, win: dict | None = None,
                kinds: dict | None = None) -> tuple[list[dict], list[dict], list[dict], list[dict], dict]:
    """Indikasi saat bor (awal → TD), lalu overpull/tag setelah TD dibagi per run: wiper (BHA bor, cleanout / HO),
    RIH casing (dipisah), atau tidak dipakai. Jenis run otomatis dari jarak sambungan; `kinds` {start run ISO: jenis} menimpa."""
    win = win or windows(db, w, shoe, td)
    if not win:
        return [], [], [], [], {}
    try:
        r = compute(db, w, t0=(win["start"] - timedelta(minutes=1)).to_pydatetime(), t1=win["end"].to_pydatetime(), points=500)
    except Exception:  # noqa: BLE001
        return [], [], [], [], {}
    dets = [] if r.get("empty") else r["detections"]
    t_td = win["td"]
    drilling = [d for d in dets if pd.Timestamp(d["start"]) >= win["start"] and not (t_td is not None and pd.Timestamp(d["start"]) >= t_td)]
    runs = _runs(db, w.id, shoe, win)
    for x in runs:
        k = (kinds or {}).get(x["start"])
        x["kind"] = k if k in cm.RUN_KINDS else x["auto"]
    # klien 19 Des: overpull / set-down setelah TD dihitung ulang per tarikan dari data 2 detik (detektor umum memakai
    # rata-rata 60 detik untuk rentang ini → pick-up "normal" bercampur waktu di slips, overpull palsu +48 klb)
    frames = _run_frames(db, w, runs)
    o = cm.DEFAULTS
    wiper, casing = [], []
    for i, x in enumerate(runs):
        x.setdefault("n", {"overpull": 0, "tag": 0})
        if x["kind"] not in ("wiper", "casing") or i not in frames:
            continue
        ev = cm.trip_pulls(frames[i], o, i + 1)
        (wiper if x["kind"] == "wiper" else casing).extend(ev)
        for d in ev:
            x["n"][d["detector"]] += 1
    return drilling, wiper, casing, runs, frames


def _run_frames(db: Session, w: Well, runs: list[dict]) -> dict[int, pd.DataFrame]:
    """Data 2 detik tiap run setelah TD yang dipakai (wiper / casing): overpull / set-down per tarikan, POOH, RIH casing."""
    from ..core.data import load_time        # noqa: PLC0415
    out = {}
    for i, x in enumerate(runs):
        if x.get("kind") not in ("wiper", "casing"):
            continue
        df = load_time(db, w.id, pd.Timestamp(x["start"]).to_pydatetime(), pd.Timestamp(x["end"]).to_pydatetime(), bucket_s=2,
                       channels=["hookload", "bit_depth", "hole_depth", "flow_in", "rpm", "trip_tank", "spp"])
        if not df.empty:
            out[i] = df
    return out


def _auto_runs(db: Session, wid: int, shoe: float, win: dict | None, kinds: dict | None) -> list[dict]:
    """Run setelah TD tanpa deteksi event (tombol event mati): cukup untuk jam casing sampai dasar."""
    if not win:
        return []
    try:
        runs = _runs(db, wid, shoe, win)
    except Exception:  # noqa: BLE001
        db.rollback()
        return []
    for x in runs:
        k = (kinds or {}).get(x["start"])
        x["kind"] = k if k in cm.RUN_KINDS else x["auto"]
    return runs


def casing_landed(db: Session, wid: int, runs: list[dict], td: float) -> pd.Timestamp | None:
    """Jam casing sampai dasar (klien 20 Des: jam open hole berhenti di sini): run casing, pertama kali shoe casing
    (bit depth) ≥ kedalaman terdalam run − 5 ft, bila terdalam ≥ TD − 150 ft (casing biasanya di-set sedikit di atas TD)."""
    best = None
    for x in runs or []:
        if x.get("kind") != "casing":
            continue
        r = db.execute(text("""
            WITH x AS (SELECT ts, bit_depth FROM ts_data WHERE well_id = :w AND record = 1 AND ts >= :a AND ts <= :b AND bit_depth IS NOT NULL)
            SELECT min(ts) FILTER (WHERE bit_depth >= (SELECT max(bit_depth) FROM x) - 5), max(bit_depth) FROM x"""),
            {"w": wid, "a": pd.Timestamp(x["start"]).to_pydatetime(), "b": pd.Timestamp(x["end"]).to_pydatetime()}).first()
        if r and r[0] and r[1] is not None and float(r[1]) >= td - 150:
            t = pd.Timestamp(r[0])
            best = t if best is None or t < best else best
    return best


def drill_hours(db: Session, wid: int, shoe: float, td: float, t_from=None, t_to=None, landed=None) -> dict | None:
    """Jam pengeboran section (klien 17 Des no. 9) dari Rec 01 time-based:
      on-bottom   = bit ≤ 1 ft dari dasar, ROP > 0, flow > 100 gpm (jeda data > 5 mnt tidak dihitung)
      mulai       = pertama kali mengebor lubang baru di bawah shoe (+5 ft); TD = pertama hole depth ≥ TD − 5 ft
      open hole   = mulai → casing sampai dasar (`landed`, klien 20 Des) atau stop time; bila tidak ada, data terakhir section
                    ini (hole depth belum melewati TD + 50 ft, yaitu sebelum section berikutnya)
    Hole depth > TD + 50 ft = lonjakan sensor / section berikutnya, tidak dipakai."""
    q = text("""
        WITH x AS (
          SELECT ts, hole_depth, hole_depth - bit_depth AS off, rop, flow_in,
                 lead(ts) OVER (ORDER BY ts) - ts AS dt
          FROM ts_data WHERE well_id = :w AND record = 1 AND hole_depth > :s AND hole_depth <= :m AND ts >= :f AND ts <= :to)
        SELECT min(ts) FILTER (WHERE off < 1 AND rop > 0 AND flow_in > 100 AND hole_depth > :s5),
               min(ts) FILTER (WHERE hole_depth >= :t5),
               max(ts),
               extract(epoch FROM sum(dt) FILTER (WHERE off < 1 AND rop > 0 AND flow_in > 100 AND dt < interval '5 min')) / 3600,
               min(hole_depth) FILTER (WHERE off < 1 AND rop > 0 AND flow_in > 100 AND hole_depth > :s5)
        FROM x""")
    r = db.execute(q, {"w": wid, "s": shoe, "s5": shoe + 5, "m": td + 50, "t5": td - 5,
                       "f": t_from if t_from is not None else datetime(1970, 1, 1, tzinfo=timezone.utc),
                       "to": t_to if t_to is not None else datetime(9999, 1, 1, tzinfo=timezone.utc)}).first()
    if not r or not r[0] or not r[3]:
        return None
    t0, t_td, t_last, h_on, d0 = r
    oh_end = "data"
    if landed is not None and pd.Timestamp(landed) < pd.Timestamp(t_last):
        t_last, oh_end = pd.Timestamp(landed).to_pydatetime(), "casing"
    elif t_to is not None and pd.Timestamp(t_last) >= pd.Timestamp(t_to) - pd.Timedelta(minutes=5):
        oh_end = "stop"
    hrs = lambda a, b: round((b - a).total_seconds() / 3600, 1) if a and b and b > a else None
    return {"start": t0.isoformat(), "td_at": t_td.isoformat() if t_td else None, "last": t_last.isoformat(),
            "on_bottom_h": round(float(h_on), 1), "section_h": hrs(t0, t_td), "oh_h": hrs(t0, t_last),
            "after_td_h": hrs(t_td, t_last), "oh_end": oh_end, "rop_avg": round((td - float(d0)) / float(h_on), 0) if h_on and d0 else None}


def _plan_out(p: dict | None) -> dict | None:
    if not p:
        return None
    return {"filename": p.get("filename"), "well": p.get("well"), "name": p.get("name"), "n": len(p.get("points") or []),
            "md_max": p.get("md_max"), "n_formations": sum(m.get("kind") == "formation" for m in p.get("markers") or []),
            "uploaded_by": p.get("uploaded_by"), "at": p.get("at"), "sheet": p.get("sheet")}


@router.post("/{wid}/well-plan")
async def upload_plan(wid: int, file: UploadFile = File(...), db: Session = Depends(get_db), u: User = Depends(require("upload"))):
    """Wellplan / directional plan dari DD (klien 17 Des), terpisah dari survey aktual. Upload ulang = mengganti."""
    w = _well(db, wid)
    try:
        p = wpl.parse_plan(await file.read(), file.filename or "plan.xlsx")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Wellplan tidak terbaca: {e}")
    p.update(uploaded_by=u.username, at=datetime.now(timezone.utc).isoformat())
    w.well_plan = p
    audit(db, u.username, "well_plan_upload", f"{w.name}: {p['filename']} ({p.get('well') or '-'}, {p.get('name') or '-'}) "
          f"{len(p['points'])} titik s.d. {p['md_max']:.0f} ft, {sum(m['kind'] == 'formation' for m in p['markers'])} formasi")
    db.commit()
    return _plan_out(p)


@router.delete("/{wid}/well-plan")
def delete_plan(wid: int, db: Session = Depends(get_db), u: User = Depends(require("well_edit"))):
    w = _well(db, wid)
    if w.well_plan:
        audit(db, u.username, "well_plan_delete", f"{w.name}: {w.well_plan.get('filename')}")
    w.well_plan = None
    db.commit()
    return {"ok": True}


@router.get("/{wid}/casing-map/init")
def init(wid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    w = _well(db, wid)
    logs = db.scalars(select(OhLog).where(OhLog.well_id == wid).order_by(OhLog.created_at.desc())).all()
    maps = db.scalars(select(CasingMap).where(CasingMap.well_id == wid).order_by(CasingMap.updated_at.desc())).all()
    ver, _p = active_ppfg(db, wid)
    rig = None
    if w.rig_id:
        from ..models import Rig   # noqa: PLC0415
        r = db.get(Rig, w.rig_id)
        rig = r.name if r else None
    return {"well": w.name, "rig": rig, "defaults": {**defaults(db, w), "rig": rig}, "cutoffs": {**cm.DEFAULTS, **{k: v for k, v in sg_defaults().items() if k in ("surge_margin", "swab_margin", "kc", "casing_closed")}},
            "ppfg": {"id": ver.id, "version": ver.version} if ver else None, "has_survey": not load_survey(db, wid).empty,
            "logs": [_log_out(x) for x in logs], "maps": [_map_out(x) for x in maps], "plan": _plan_out(w.well_plan),
            "casing_tallies": [tly.summary(t) for t in w.tallies or [] if t.get("kind") == "casing"]}


def _log_out(x: OhLog) -> dict:
    d = x.data or {}
    return {"id": x.id, "filename": x.filename, "gr_curve": d.get("gr_curve"), "cal_curve": d.get("cal_curve"), "res_curve": d.get("res_curve"),
            "res_curves": list(d.get("res_all") or {}), "md_min": d.get("md_min"), "md_max": d.get("md_max"), "source": d.get("source"), "offset_ft": d.get("offset_ft"), "uploaded_by": x.uploaded_by,
            "created_at": x.created_at.isoformat() if x.created_at else None}


def _map_out(x: CasingMap) -> dict:
    return {"id": x.id, "title": x.title, "inputs": x.inputs, "zones": x.zones, "notes": x.notes, "created_by": x.created_by,
            "updated_at": x.updated_at.isoformat() if x.updated_at else None}


@router.post("/{wid}/oh-logs")
async def upload_log(wid: int, file: UploadFile = File(...), note: str = Form(""), offset_ft: str = Form(""),
                     db: Session = Depends(get_db), u: User = Depends(require("upload"))):
    w = _well(db, wid)
    content = await file.read()
    try:
        off = float(offset_ft) if offset_ft.strip() else None
    except ValueError:
        raise HTTPException(400, "Offset sensor (ft) harus angka") from None
    if off is not None and not 0 <= off <= 300:
        raise HTTPException(400, "Offset sensor 0–300 ft")
    try:
        logs = cm.parse_oh_logs(content, file.filename or "log.las", off)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Log tidak terbaca: {e}")
    xs = []
    for name, data in logs:
        x = OhLog(well_id=wid, filename=name, data=data, note=note, uploaded_by=u.username)
        db.add(x)
        xs.append(x)
        audit(db, u.username, "oh_log_upload", f"{w.name}: {name} GR={data['gr_curve']} CAL={data['cal_curve']} RES={data['res_curve']} "
              f"{data['md_min']:.0f}–{data['md_max']:.0f} ft" + (f" realtime offset {data['offset_ft']:g} ft" if data.get("offset_ft") is not None else ""))
    db.commit()
    best = max(xs, key=lambda x: x.data["md_max"] - x.data["md_min"])     # zip berisi beberapa log: pilih yang terpanjang
    return {**_log_out(best), "n_logs": len(xs)}


@router.delete("/{wid}/oh-logs/{lid}")
def delete_log(wid: int, lid: int, db: Session = Depends(get_db), u: User = Depends(require("well_edit"))):
    x = db.get(OhLog, lid)
    if not x or x.well_id != wid:
        raise HTTPException(404, "Log tidak ditemukan")
    db.delete(x)
    audit(db, u.username, "oh_log_delete", x.filename)
    db.commit()
    return {"ok": True}


def _casing_in(db: Session, w: Well, runs: list[dict], frames: dict | None = None) -> tuple[list[pd.DataFrame], dict | None]:
    """Run casing: data 2 detik → (data 10 detik untuk alert casing tertahan, joint TIH dari trip performance untuk
    kecepatan aktual RIH casing vs batas surge). Klien 19 Des."""
    from ..core import trips as tp           # noqa: PLC0415
    from ..core.data import load_time        # noqa: PLC0415
    held, joints, pump = [], [], []
    for i, x in enumerate(runs):
        if x.get("kind") != "casing":
            continue
        df = (frames or {}).get(i)
        if df is None:
            df = load_time(db, w.id, pd.Timestamp(x["start"]).to_pydatetime(), pd.Timestamp(x["end"]).to_pydatetime(), bucket_s=2,
                           channels=["hookload", "bit_depth", "hole_depth", "flow_in", "spp"])
        if df.empty:
            continue
        if "spp" in df:     # jendela pompa: SPP aktual saat washdown (median 30 dtk, flow > 50 gpm)
            p = df[["bit_depth", "flow_in", "spp"]].resample("30s").median().dropna()
            p = p[p["flow_in"] > 50]
            pump += [{"md": float(a), "q": float(b), "spp": float(c)} for a, b, c in p.itertuples(index=False)]
        held.append(df[["hookload", "bit_depth", "flow_in"]].resample("10s").mean().dropna(how="all"))
        try:
            r = tp.analyze(df, unit="joint", bench=None)
        except Exception:  # noqa: BLE001
            continue
        joints += r.get("stands") or []
    return held, ({"joints": joints, "pump": pump} if joints or pump else None)


def _pooh_in(db: Session, w: Well, runs: list[dict], si: dict | None, frames: dict | None = None) -> dict | None:
    """Stand TOH di run wiper / POOH BHA setelah TD (trip performance, 2 detik) + trip tank, untuk analisa POOH."""
    from ..core import trips as tp           # noqa: PLC0415
    from ..core.data import load_time        # noqa: PLC0415
    stands, tts = [], []
    k = 0
    for i, x in enumerate(runs):
        if x.get("kind") != "wiper":
            continue
        a, b = pd.Timestamp(x["start"]), pd.Timestamp(x["end"])
        df = (frames or {}).get(i)
        if df is None:
            df = load_time(db, w.id, a.to_pydatetime(), b.to_pydatetime(), bucket_s=2,
                           channels=["hookload", "bit_depth", "hole_depth", "flow_in", "trip_tank"])
        if df.empty:
            continue
        try:
            r = tp.analyze(df, unit="stand", bench=None)
        except Exception:  # noqa: BLE001
            continue
        for s_ in r.get("stands") or []:
            stands.append({**s_, "trip": s_["trip"] + k})
        k += 1000
        if "trip_tank" in df and df["trip_tank"].notna().sum() > 10:
            tts.append(df["trip_tank"])
    if not stands:
        return None
    string = (si or {}).get("string") or ()
    top = next((it for it in reversed(string) if it[2] is None), string[-1] if string else None)
    return {"stands": stands, "tt": pd.concat(tts).sort_index() if tts else None,
            "pipe_od": float(top[1]) if top else None, "pipe": top[0] if top else None}


def sg_defaults() -> dict:
    from ..core import surge   # noqa: PLC0415
    return surge.DEFAULTS


class AnalyzeIn(BaseModel):
    shoe: float
    td: float
    bit: float
    mw: float | None = None
    log_id: int | None = None
    vs_az: float | None = None
    events: bool = True
    opt: dict | None = None
    lang: str = "id"
    t_start: str | None = None      # WIB 'YYYY-MM-DDTHH:MM' atau ISO; kosong = otomatis
    t_end: str | None = None
    run_kinds: dict[str, str] | None = None   # {start run ISO: wiper | casing | skip}
    casing: str | None = None       # '7"', '9-5/8"' (surge RIH casing)
    casing_tally: str | None = None


def _surge_in(w: Well, body: AnalyzeIn, db: Session | None = None) -> dict | None:
    """Masukan model surge / swab: reologi & ID casing atas dari Section (baris di TD), OD casing dari isian / casing tally,
    string bor dari Section (tally / katalog) → tally BHA yang bitnya cocok → katalog per ukuran lubang."""
    from ..core import hydraulics as hy        # noqa: PLC0415
    from ..core import sections as sec         # noqa: PLC0415
    from ..core.tally_file import size_in      # noqa: PLC0415
    st = sec.section_at(w.sections, body.td - 1, None) or {}
    from ..core.data import load_mw             # noqa: PLC0415
    mw_tab = load_mw(db, w.id) if db is not None else None
    if st.get("hole_size") and abs(float(st["hole_size"]) - body.bit) > 0.5:
        st = {}                                 # baris section bukan lubang ini
    pv, yp = st.get("pv"), st.get("yp")
    r = hy.Rheo(float(pv or hy.DEFAULT_PV), float(yp or hy.DEFAULT_YP))
    ct = tly.by_name(w.tallies, body.casing_tally) if body.casing_tally else None
    od = size_in(body.casing or "", lead=False) or (tly.summary(ct)["od"] if ct else None)
    string = None
    try:
        pre = st.get("preset")
        if pre and str(pre).startswith(hy.TALLY_PREFIX) and tly.by_name(w.tallies, pre[len(hy.TALLY_PREFIX):]):
            string = hy.string_from_tally(tly.by_name(w.tallies, pre[len(hy.TALLY_PREFIX):]))
        elif (tb := tly.for_hole(w.tallies, body.bit)) is not None:
            string = hy.string_from_tally(tb)
        else:
            string = hy.string_for_hole(body.bit, pre if pre and pre in hy.bd.load_catalog()["presets"] else None)
    except (ValueError, KeyError):
        string = None
    return {"rheo": r, "rheo_src": "section" if pv and yp else "default", "casing_id": float(st.get("casing_id") or hy.casing_id_for(body.bit)),
            "casing_od": od, "casing_inner": tly.summary(ct)["id"] if ct else None, "casing_label": (body.casing or "").strip() or (f'{od:g}"' if od else None),
            "string": string[1] if string else None, "string_name": string[0] if string else None,
            "mw_tab": mw_tab}


@router.post("/{wid}/casing-map/analyze")
def analyze(wid: int, body: AnalyzeIn, db: Session = Depends(get_db), _: User = Depends(current_user)):
    w = _well(db, wid)
    if not 0 <= body.shoe < body.td:
        raise HTTPException(400, "Shoe harus lebih dangkal dari TD")
    if not 3 <= body.bit <= 36:
        raise HTTPException(400, "Ukuran bit / lubang tidak wajar (3–36 in)")
    log = None
    if body.log_id:
        x = db.get(OhLog, body.log_id)
        if not x or x.well_id != wid:
            raise HTTPException(404, "Log tidak ditemukan")
        log = x.data
    _v, ppfg = active_ppfg(db, wid)
    try:
        win = windows(db, w, body.shoe, body.td, body.t_start, body.t_end)
    except (ValueError, TypeError):
        raise HTTPException(400, "Start / stop time tidak terbaca (format tanggal & jam)")
    if win and win["end"] <= win["start"]:
        raise HTTPException(400, "Stop time harus setelah start time")
    drilling, wiper, casing, runs, frames = _detections(db, w, body.shoe, body.td, win, body.run_kinds) if body.events and win else ([], [], [], [], {})
    out = cm.analyze(shoe=body.shoe, td=body.td, bit=body.bit, mw=body.mw, survey=load_survey(db, wid), ppfg=ppfg,
                     drill=_drill(db, wid, body.shoe, body.td), log=log, detections=drilling, wiper=wiper, opt=body.opt,
                     vs_az=body.vs_az, plan=wpl.frame(w.well_plan), markers=(w.well_plan or {}).get("markers"), lang=body.lang,
                     casing_events=casing, surge_in=(si := _surge_in(w, body, db)),
                     pooh_in=_pooh_in(db, w, runs, si, frames) if body.events and runs else None, runs=runs,
                     held_in=(ci := _casing_in(db, w, runs, frames) if body.events and runs else ([], None))[0], rih_in=ci[1])
    out["stats"]["hours"] = drill_hours(db, wid, body.shoe, body.td, win["start"] if win else None,
                                        win["end"] if win and (win.get("manual") or {}).get("end") else None,
                                        casing_landed(db, wid, runs or _auto_runs(db, w.id, body.shoe, win, body.run_kinds), body.td))
    out["window"] = None if not win else {"auto": win["auto"], "start": iso(win["start"]), "td": iso(win["td"]), "end": iso(win["end"]),
                                          "next_section": win["next_section"], "manual": win["manual"]}
    out["runs"] = runs
    out["phase"] = cm.phase(runs) if win and win["td"] is not None else "pre"
    out["plan"] = _plan_out(w.well_plan)
    return out


def _clean_notes(n: dict) -> dict:
    """Teks catatan (maks 1.500 karakter) + `sch`: catatan / highlight di well schematic (klien 20 Des),
    maks 30 × {md, text ≤ 120, color hex}."""
    out = {k: str(v)[:1500] for k, v in (n or {}).items() if k != "sch"}
    sch = []
    for x in (n or {}).get("sch") or []:
        try:
            md = float(x.get("md"))
        except (TypeError, ValueError, AttributeError):
            continue
        col = str(x.get("color") or "")
        sch.append({"md": round(md, 1), "text": str(x.get("text") or "")[:120],
                    "color": col if len(col) == 7 and col.startswith("#") and all(c in "0123456789abcdefABCDEF" for c in col[1:]) else "#F2C94C"})
    if sch:
        out["sch"] = sch[:30]
    return out


class MapIn(BaseModel):
    title: str = ""
    inputs: dict
    zones: list[dict]
    notes: dict = {}


def _clean_zones(z: list[dict]) -> list[dict]:
    out = []
    for i, x in enumerate(z[: cm.MAX_ALERTS]):
        try:
            a, b = float(x["a"]), float(x["b"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, f"Zona {i + 1}: isi From dan To (ft)")
        if b <= a:
            raise HTTPException(400, f"Zona {i + 1}: To harus lebih dalam dari From")
        out.append({"type": str(x.get("type") or "custom"), "a": round(a), "b": round(b), "title": str(x.get("title") or "")[:80],
                    "color": str(x.get("color") or "1AA39A")[:6], "desc": str(x.get("desc") or "")[:400],
                    "rec": str(x.get("rec") or "")[:800], "level": x.get("level") if x.get("level") in cm.LEVEL_W else "ADVISORY",
                    "show": x.get("show") is not False, "score": float(x["score"]) if isinstance(x.get("score"), (int, float)) else None})
    return out


@router.post("/{wid}/casing-maps")
def save_map(wid: int, body: MapIn, db: Session = Depends(get_db), u: User = Depends(require("report"))):
    w = _well(db, wid)
    x = CasingMap(well_id=wid, title=body.title[:200], inputs=body.inputs, zones=_clean_zones(body.zones),
                  notes=_clean_notes(body.notes), created_by=u.username)
    db.add(x)
    audit(db, u.username, "casing_map_save", f"{w.name}: {x.title}")
    db.commit()
    return _map_out(x)


@router.put("/{wid}/casing-maps/{mid}")
def update_map(wid: int, mid: int, body: MapIn, db: Session = Depends(get_db), u: User = Depends(require("report"))):
    x = db.get(CasingMap, mid)
    if not x or x.well_id != wid:
        raise HTTPException(404, "Peta tidak ditemukan")
    x.title, x.inputs, x.zones = body.title[:200], body.inputs, _clean_zones(body.zones)
    x.notes = _clean_notes(body.notes)
    audit(db, u.username, "casing_map_update", x.title)
    db.commit()
    return _map_out(x)


@router.delete("/{wid}/casing-maps/{mid}")
def delete_map(wid: int, mid: int, db: Session = Depends(get_db), u: User = Depends(require("report_delete"))):
    x = db.get(CasingMap, mid)
    if not x or x.well_id != wid:
        raise HTTPException(404, "Peta tidak ditemukan")
    db.delete(x)
    audit(db, u.username, "casing_map_delete", x.title)
    db.commit()
    return {"ok": True}
