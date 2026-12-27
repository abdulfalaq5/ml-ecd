"""Live Monitor, Profil Depth, Analisis Anomali (cut-off)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import wellbore as wbg
from ..core.analysis import compute, delta_ecd_range, f, rathole_zone, series
from ..core.data import active_ppfg, load_depth_profile, load_mw, load_mw_changes, load_survey, time_range
from ..core import incidents as inc
from ..core import ecd_profile as ep
from ..core.features import STATES
from ..core.rathole import analyze as rathole_analyze
from ..core.margins import _tvd_of, ecd_at_depth, lower_bound, oh_factor, open_hole_extremes, shoe_series
from ..db import get_db
from ..models import Event, MudWeight, User, Well
from ..security import current_user

router = APIRouter(prefix="/api/wells", tags=["monitor"])

TRACK_COLS = ["bit_depth", "hole_depth", "block_pos", "rop", "hookload", "wob", "torque", "rpm", "spp", "flow_in",
              "flow_out_pct", "active_pit", "gain_loss", "ecd", "anp", "ecd_pred", "ecd_lo", "ecd_hi", "mw", "fg_bit",
              "lower_bit", "fg_oh", "fg_md", "margin_up", "margin_up_bit", "margin_up_oh", "margin_low", "margin_static", "risk",
              "ecd_po", "ecd_po_hi", "spp_excess", "sensor_md"]


def _well(db: Session, wid: int) -> Well:
    w = db.get(Well, wid)
    if not w:
        raise HTTPException(404, "Sumur tidak ditemukan")
    return w


def _t(s: str | None) -> datetime | None:
    if not s:
        return None
    t = pd.Timestamp(s)
    if t.tzinfo is None:
        t = t.tz_localize("Asia/Jakarta")
    return t.tz_convert("UTC").to_pydatetime()


def _model_out(m):
    if not m:
        return None
    return {"id": m.id, "name": f"ecd-{m.algo} v{m.version}", "status": m.status}


def mw_source(db: Session, wid: int, last: pd.Series, ts) -> dict | None:
    """Asal MW di baris terakhir: isian per waktu (sejak jam isian itu), file Rec 04, atau isian per kedalaman."""
    if pd.isna(last.get("mw")):
        return None
    if bool(last.get("mw_timed")):
        ch = load_mw_changes(db, wid)
        ch = ch[ch["ts"] <= ts]
        return {"kind": "time", "since": ch["ts"].iloc[-1].isoformat() if len(ch) else None}
    from_file = db.scalar(select(MudWeight.id).where(MudWeight.well_id == wid, MudWeight.file_id.is_not(None)).limit(1))
    return {"kind": "file" if from_file else "manual", "since": None}


@router.get("/{wid}/monitor")
def monitor(wid: int, t0: str | None = None, t1: str | None = None, minutes: int | None = Query(None, le=10080),
            points: int = Query(1500, le=5000),
            db: Session = Depends(get_db), _: User = Depends(current_user)):
    w = _well(db, wid)
    r = compute(db, w, _t(t0), _t(t1), points, minutes=minutes)
    if r.get("empty"):
        return {"empty": True}
    df = r["df"]
    last = df.iloc[-1]
    now = datetime.now(timezone.utc)
    fresh = (now - r["data_end"]).total_seconds() / 60
    ppfg = r["ppfg"]
    shoe_now = shoe_series(df.tail(1), w.sections, w.shoe_md).iloc[-1] if len(df) else w.shoe_md
    oh = open_hole_extremes(r["ppfg_rows"], None if pd.isna(shoe_now) else float(shoe_now), float(last.get("hole_depth") or last.get("bit_depth") or np.nan))
    valid_feats = int(sum(pd.notna(last.get(c)) for c in ["flow_in", "spp", "rpm", "wob", "rop", "hookload", "torque",
                                                           "bit_depth", "tvd_bit", "mw", "block_vel", "off_bottom"]))
    missing = [c for c in ["flow_in", "spp", "rpm", "wob", "rop", "hookload", "torque", "bit_depth", "tvd_bit", "mw"]
               if pd.isna(last.get(c))]
    ecd_oh = None                               # ECD di titik terlemah open hole (klien 28 Des)
    if oh["fg_min"] is not None and pd.notna(last.get("ecd_ref")):
        pr = r["ppfg_rows"]
        k = oh_factor(last.get("bit_depth"), _tvd_of(pr, last.get("bit_depth"))[0], oh["fg_min_md"], _tvd_of(pr, oh["fg_min_md"])[0])
        ecd_oh = float(ecd_at_depth(last.get("ecd_ref"), last.get("mw") if pd.notna(last.get("mw")) else np.nan, k))
    kind = "m" if pd.notna(last.get("ecd")) else ("v" if pd.notna(last.get("ecd_pred")) else None)
    snap = {
        "ts": df.index[-1].isoformat(), "state": last.get("state"), "state_label": STATES.get(last.get("state"), ""),
        "bit_depth": f(last.get("bit_depth"), 0), "hole_depth": f(last.get("hole_depth"), 0),
        "ecd": f(last.get("ecd_ref")), "ecd_kind": kind, "ecd_lo": f(last.get("ecd_lo")), "ecd_hi": f(last.get("ecd_hi")),
        "ecd_measured": f(last.get("ecd")), "ecd_pred": f(last.get("ecd_pred")), "ecd_model": f(last.get("ecd_model")),
        "cal_offset": f(last.get("cal_offset")), "cal_age_h": f(last.get("cal_age_h"), 1),
        "sensor_md": f(last.get("sensor_md"), 0), "pwd_offset_ft": f(last.get("pwd_offset_ft"), 0),
        "ecd_po": f(last.get("ecd_po")), "ecd_po_hi": f(last.get("ecd_po_hi")), "spp_excess": f(last.get("spp_excess"), 0),
        "fg_bit": f(last.get("fg_bit")), "fg_oh": oh["fg_min"], "fg_oh_md": oh["fg_min_md"],
        "lower_bit": f(last.get("lower_bit")), "lower_oh": oh["lower_max"], "lower_md": f(last.get("lower_md")), "mw": f(last.get("mw")),
        "delta_ecd": f(last.get("ecd_ref") - last.get("mw")) if pd.notna(last.get("ecd_ref")) and pd.notna(last.get("mw")) else None,
        "delta_range": delta_ecd_range(r["df_full"], r["t0"], r["t1"]),
        "margin_up_bit": f(last.get("fg_bit") - last.get("ecd_ref")) if pd.notna(last.get("fg_bit")) and pd.notna(last.get("ecd_ref")) else None,
        "margin_up_oh": f(oh["fg_min"] - ecd_oh) if oh["fg_min"] is not None and ecd_oh is not None else None, "ecd_oh": f(ecd_oh),
        "margin_low": f(last.get("ecd_ref") - last.get("lower_bit")) if pd.notna(last.get("lower_bit")) and pd.notna(last.get("ecd_ref")) else None,
        "margin_static": f(last.get("margin_static")), "level": last.get("level"), "reason": last.get("reason"),
        "low_conf": bool(last.get("low_conf")), "ood": bool(last.get("ood")), "risk": f(last.get("risk")),
        "interval_half": f((last.get("ecd_hi") - last.get("ecd_lo")) / 2) if pd.notna(last.get("ecd_hi")) else None,
        "zone": rathole_zone(w, f(last.get("bit_depth"), 0), df.index[-1]),
    }
    if fresh > 10 and w.role == "shadow":
        snap["level"] = "UNAVAILABLE"
        snap["reason"] = f"data terakhir {fresh:.0f} mnt lalu"
    meta = {"well": w.name, "section": w.section, "shoe_md": w.shoe_md, "shoes": wbg.shoes(w.geometry, w.sections, w.shoe_md), "rathole": w.rathole, "fresh_min": f(fresh, 0),
            "data_start": r["data_start"].isoformat(), "data_end": r["data_end"].isoformat(),
            "t0": r["t0"].isoformat(), "t1": r["t1"].isoformat(), "bucket_s": r["bucket_s"],
            "model": _model_out(r["model"]), "valid_features": valid_feats, "total_features": 12, "missing": missing,
            "mw_source": mw_source(db, wid, last, df.index[-1]),
            "ppfg": {"id": ppfg.id, "version": ppfg.version, "status": ppfg.status, "approved_by": ppfg.approved_by,
                     "approved_at": ppfg.approved_at.isoformat() if ppfg.approved_at else None} if ppfg else None}
    s = series(df, TRACK_COLS)
    s["state"] = df["state"].tolist()
    s["level"] = df["level"].tolist()
    return {"empty": False, "meta": meta, "snapshot": snap, "series": s,
            "detections": r["detections"][-50:][::-1]}


@router.get("/{wid}/anomaly")
def anomaly(wid: int, t0: str | None = None, t1: str | None = None, cutoff: str | None = None,
            points: int = Query(1200, le=5000), db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Mode cut-off: engine hanya melihat data ≤ cutoff; data setelahnya dikirim terpisah (verifikasi, abu-abu)."""
    w = _well(db, wid)
    c = _t(cutoff)
    full = compute(db, w, _t(t0), _t(t1), points)
    if full.get("empty"):
        return {"empty": True}
    r = compute(db, w, full["t0"], full["t1"], points, cutoff=c) if c else full
    cols = ["hookload", "torque", "spp", "flow_in", "flow_out_pct", "active_pit", "rpm", "wob", "rop", "off_bottom", "bit_depth",
            "ecd", "ecd_pred", "ecd_lo", "ecd_hi", "mw", "fg_bit", "lower_bit", "risk"]
    seen = series(r["df"], cols) if not r.get("empty") else {"t": []}
    seen["state"] = r["df"]["state"].tolist() if not r.get("empty") else []
    after = None
    if c:
        rest = full["df"][full["df"].index > c]
        after = series(rest, ["hookload", "torque", "spp", "wob", "rop", "flow_out_pct", "active_pit", "ecd_pred", "risk"])
    events = db.scalars(select(Event).where(Event.well_id == wid, Event.review_status == "Dikonfirmasi")
                        .order_by(Event.onset)).all()
    ev = [{"id": e.id, "onset": e.onset.isoformat(), "category": e.category, "level": e.level, "md": e.md,
           "detail": e.detail} for e in events]
    dets = [] if r.get("empty") else r["detections"]
    # lead time: indikasi pertama & warning pertama sebelum tiap event terkonfirmasi kategori stuck/pack-off/loss
    leads = []
    for e in events:
        prior = [d for d in dets if pd.Timestamp(d["start"]) <= pd.Timestamp(e.onset)]
        warn = [d for d in prior if d["level"] in ("WARNING", "CRITICAL")]
        first = prior[0] if prior else None
        fw = warn[0] if warn else None
        leads.append({"event": e.category, "onset": e.onset.isoformat(),
                      "first": first["start"] if first else None,
                      "first_lead_min": f((pd.Timestamp(e.onset) - pd.Timestamp(first["start"])).total_seconds() / 60, 0) if first else None,
                      "warning": fw["start"] if fw else None,
                      "warning_lead_min": f((pd.Timestamp(e.onset) - pd.Timestamp(fw["start"])).total_seconds() / 60, 0) if fw else None})
    return {"empty": False, "well": w.name, "t0": full["t0"].isoformat(), "t1": full["t1"].isoformat(),
            "cutoff": c.isoformat() if c else None, "data_start": full["data_start"].isoformat(),
            "data_end": full["data_end"].isoformat(), "seen": seen, "after": after, "detections": dets, "incidents": inc.group(dets),
            "events": ev, "lead_times": leads, "model": _model_out(full["model"]),
            "ecd_measured_available": bool(full["df"]["ecd"].notna().any()) if "ecd" in full["df"] else False}


@router.get("/{wid}/incidents")
def incident_summary(wid: int, days: int = Query(3, ge=1, le=7), db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Ringkasan kejadian N hari terakhir data: WARNING/CRITICAL digabung per kejadian + zona kedalaman berulang."""
    w = _well(db, wid)
    _lo, hi = time_range(db, w.id)
    if hi is None:
        return {"empty": True}
    r = compute(db, w, hi - timedelta(days=days), hi, 300)
    if r.get("empty"):
        return {"empty": True}
    g = inc.group(r["detections"])
    return {"empty": False, "t0": r["t0"].isoformat(), "t1": r["t1"].isoformat(), "days": days, "n_all": len(r["detections"]),
            "n_warning": sum(x["n"] for x in g), "incidents": g, "zones": inc.zones(g)}


_PROF_CACHE: dict = {}


def _profile_time(db: Session, w, mw: pd.DataFrame, sv: pd.DataFrame):
    """Seluruh data berbasis waktu sumur (bucket 60 dtk) → ECD terukur per 10 ft kedalaman sensor + MW saat dibor."""
    from ..core.data import load_time
    from ..core.features import add_features
    df = load_time(db, w.id, bucket_s=60)
    if df.empty:
        return None, None
    df = add_features(df, mw, sv, w.sections)
    return ep.from_time(df), ep.mw_drilled(df)


@router.get("/{wid}/profile")
def profile(wid: int, ppfg_version: int | None = None, db: Session = Depends(get_db), _: User = Depends(current_user)):
    w = _well(db, wid)
    ver, pp = active_ppfg(db, wid, ppfg_version)
    mw = load_mw(db, wid)
    sv = load_survey(db, wid)
    ecd_d = load_depth_profile(db, wid, 2, 10.0)
    lo, hi = time_range(db, wid)
    tkey = (wid, pd.Timestamp(hi).isoformat() if hi is not None else None, str(w.sections), len(mw.attrs.get("changes", [])))
    if tkey not in _PROF_CACHE:
        if len(_PROF_CACHE) > 50:
            _PROF_CACHE.clear()
        _PROF_CACHE[tkey] = _profile_time(db, w, mw, sv) if hi is not None else (None, None)
    ecd_t, mw_t = _PROF_CACHE[tkey]
    ecd_m = ep.merge(ecd_d, ecd_t)
    mw_src = "rec04"
    if not len(mw) and mw_t is not None and len(mw_t):
        mw, mw_src = mw_t, "drilled"

    def thin(df, n=800):
        return df.iloc[:: max(1, len(df) // n)] if len(df) else df

    ppt = thin(pp)
    out_pp = {c: [f(x, 3) for x in ppt[c]] for c in ("md", "tvd", "pp", "sfg", "fg_min", "fg_max")} if len(ppt) else {}
    mwt = thin(mw)
    # tabel interval: pecah per perubahan MW (atau tiap 500 ft)
    rows = []
    if len(pp) and len(mw):
        top, bot = float(max(pp.md.min(), mw.md.min())), float(min(pp.md.max(), mw.md.max()))
        edges = np.arange(np.floor(top / 500) * 500, bot + 500, 500)
        lb = lower_bound(pp)
        for a, b in zip(edges[:-1], edges[1:]):
            seg = pp[(pp.md >= a) & (pp.md < b)]
            mseg = mw[(mw.md >= a) & (mw.md < b)]
            if seg.empty or mseg.empty:
                continue
            lbs = lb.loc[seg.index]
            mwv = float(mseg.mw.median())
            ecdv = ecd_m[(ecd_m.md >= a) & (ecd_m.md < b)]["ecd"].dropna() if len(ecd_m) else pd.Series(dtype=float)
            ecdmed = float(ecdv.median()) if len(ecdv) else None
            low_m = mwv - float(lbs.max()) if lbs.notna().any() else None
            rows.append({"a": float(a), "b": float(b), "pp": f(seg.pp.max()), "sfg": f(seg.sfg.max()), "mw": f(mwv),
                         "ecd": f(ecdmed), "fg_min": f(seg.fg_min.min()), "low_margin": f(low_m),
                         "up_margin": f(float(seg.fg_min.min()) - ecdmed) if ecdmed and seg.fg_min.notna().any() else None,
                         "flag": "MW < batas bawah" if low_m is not None and low_m < 0 else "dalam window"})
    bad = [r for r in rows if r["low_margin"] is not None and r["low_margin"] < 0]
    last_hole = None
    return {"well": w.name, "shoe_md": w.shoe_md, "shoes": wbg.shoes(w.geometry, w.sections, w.shoe_md), "rathole": w.rathole,
            "ppfg": {"id": ver.id, "version": ver.version, "status": ver.status, "approved_by": ver.approved_by} if ver else None,
            "pp": out_pp, "mw": {"md": [f(x, 1) for x in mwt.md], "mw": [f(x) for x in mwt.mw]} if len(mwt) else {},
            "survey": {"md": [f(x, 1) for x in sv.md], "tvd": [f(x, 1) for x in sv.tvd]} if len(sv) else {},
            "ecd_measured": {"md": [f(x, 1) for x in ecd_m.md], "ecd": [f(x) for x in ecd_m.ecd], "src": list(ecd_m.src)} if len(ecd_m) else {},
            "ecd_sources": {"depth_max_md": f(ecd_m.md[ecd_m.src == "d"].max(), 0) if (ecd_m.src == "d").any() else None,
                            "time_max_md": f(ecd_m.md[ecd_m.src == "t"].max(), 0) if (ecd_m.src == "t").any() else None,
                            "n_depth": int((ecd_m.src == "d").sum()) if len(ecd_m) else 0, "n_time": int((ecd_m.src == "t").sum()) if len(ecd_m) else 0,
                            "data_end": pd.Timestamp(hi).isoformat() if hi is not None else None},
            "mw_src": mw_src,
            "intervals": rows, "mw_below": bad, "hole_depth": last_hole}


_WIN_CACHE: dict = {}


LOOK_H = 4.0


def _lookahead(db: Session, w, c: pd.Timestamp, ppfg: pd.DataFrame) -> dict:
    """Ramalan otomatis 4 jam dari parameter 1 jam terakhir (sama dengan isian awal halaman ECD Forecast tanpa data
    sesudah jam mulai), tanpa sambung pipa. Gagal (mis. pompa mati / belum ada acuan) → alasan, kartu tetap tampil."""
    from ..core import forecast as fc
    from ..core.data import load_survey
    from . import forecast as rf
    try:
        rec, pred = rf._predictor(db)
        df = rf._frame(db, w, c - rf.WARMUP, c)
        hist = df[df.index <= c]
        ref = fc.reference(hist, pred)
        cfg, sect, shoe = rf._setup(w, hist, c, {}, strict=False)
        th = rf.thresholds(db)
        res = fc.forecast(hist, fc.hold_plan(ref, LOOK_H), pred, load_survey(db, w.id), ppfg if len(ppfg) else None, shoe, th, cfg,
                          connections=False, both=False, ref=ref)
        out = fc.lookahead(res["timeline"], ref, float(th.get("warning_margin", fc.DEFAULT_TH["warning_margin"])))
        out["warnings"] = res.get("warnings", [])[:3]
        if not out.get("empty"):
            sv = load_survey(db, w.id)

            def run(q: float, mw: float) -> pd.DataFrame:
                plan = [{**seg, "flow": q, "mw": mw} for seg in fc.hold_plan(ref, LOOK_H)]
                return fc.forecast(hist, plan, pred, sv, ppfg if len(ppfg) else None, shoe, th, cfg,
                                   connections=False, both=False, ref=ref)["timeline"]
            try:
                hs = (sect or {}).get("hole_size")
                qlo, qhi = fc.corridor_flow_min(hs, th)
                out["corridor"] = fc.corridor(run, ref, float(th.get("steer_margin", 0.15)), qlo, qhi,
                                              float(th.get("steer_mw_step", 0.2)), hole_size=hs)
            except Exception as e:  # noqa: BLE001 — koridor tambahan, look-ahead tetap tampil
                out["corridor"] = {"empty": True, "reason": str(e)[:200]}
        return out
    except Exception as e:      # noqa: BLE001 — look-ahead tambahan, jangan menggagalkan kartu
        return {"empty": True, "reason": str(e)[:200]}


@router.get("/{wid}/window-live")
def window_live(wid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Klien 25 Des: mud weight window realtime per kedalaman untuk Live Monitor — PP / SFG / FG / MW dari shoe section aktif
    sampai 1.000 ft di depan bit, ECD terukur (PWD) dan ECD ⓥ per 10 ft sepanjang section (kedalaman sensor), nilai saat ini,
    dan FG min di depan bit. Dihitung ulang hanya bila ada data baru (cache per ujung data)."""
    from ..core import forecast as fc
    from ..core import sections as sec
    w = _well(db, wid)
    lo, hi = time_range(db, w.id)
    if lo is None:
        return {"empty": True}
    ver, pp = active_ppfg(db, w.id, None)
    key = (w.id, pd.Timestamp(hi).isoformat(), ver.id if ver else None, str(w.sections))
    if key in _WIN_CACHE:
        return _WIN_CACHE[key]
    r = compute(db, w, None, None, 1500, minutes=72 * 60)
    if r.get("empty"):
        return {"empty": True}
    df = r["df"]
    last = df.iloc[-1]
    hole = float(df["hole_reached"].dropna().iloc[-1]) if "hole_reached" in df and df["hole_reached"].notna().any() else float(last.get("hole_depth") or np.nan)
    bit = float(last.get("bit_depth")) if pd.notna(last.get("bit_depth")) else hole
    row = sec.section_at(w.sections, hole, df.index[-1]) or {}
    shoe = row.get("shoe_md") if row.get("shoe_md") is not None and row.get("shoe_md") < hole else w.shoe_md
    off = float(last.get("pwd_offset_ft")) if pd.notna(last.get("pwd_offset_ft")) else 0.0
    hcol = "hole_reached" if "hole_reached" in df else "hole_depth"
    top = shoe if shoe is not None else max(0.0, bit - 1000)
    ahead = fc.fg_ahead(pp, bit)
    bot = bit + max(300.0, (ahead["dist"] + 150) if ahead else 300.0)
    look = _lookahead(db, w, pd.Timestamp(hi), pp)
    if not look.get("empty") and look.get("end_md"):
        bot = max(bot, float(look["end_md"]) + 100.0)
    prof = None
    if len(pp):
        x = np.unique(np.linspace(max(0.0, top - 50), min(bot, float(pp["md"].max())), 300).round(1))
        from ..core.data import interp as _interp
        rr = lambda v: [None if np.isnan(a) else round(float(a), 2) for a in v]  # noqa: E731
        prof = {"md": [float(a) for a in x], **{c: rr(_interp(x, pp["md"], pp[c])) if c in pp else [None] * len(x) for c in ("pp", "sfg", "fg_min")}}
    mw = load_mw(db, w.id)
    mwp = mw[(mw.md >= top - 50) & (mw.md <= bot)] if len(mw) else mw
    ecd_now = last.get("ecd_ref")
    out = {"empty": False, "well": w.name, "t": df.index[-1].isoformat(), "data_end": pd.Timestamp(hi).isoformat(),
           "bit": f(bit, 0), "hole": f(hole, 0), "shoe_md": shoe, "top": top, "bottom": bot, "pwd_offset_ft": off,
           "hole_size": row.get("hole_size"), "ppfg": {"version": ver.version, "status": ver.status} if ver else None,
           "profile": prof, "mw": {"md": [f(x, 1) for x in mwp.md], "mw": [f(x) for x in mwp.mw]} if len(mwp) else None,
           "mw_now": f(last.get("mw")), "ecd_now": f(ecd_now), "ecd_kind": "m" if pd.notna(last.get("ecd")) and last.get("ecd") == ecd_now else "v",
           "ecdv_now": f(last.get("ecd_pred")), "sensor_md": f(last.get("sensor_md"), 0),
           "pwd": fc.pwd_by_depth(df, off, top, hole_col=hcol), "ecdv": fc.ecdv_by_depth(df, off, top, hole_col=hcol),
           "fg_ahead": ahead, "lower_bit": f(last.get("lower_bit")), "fg_bit": f(last.get("fg_bit"))}
    out["lookahead"] = look
    if len(_WIN_CACHE) > 50:
        _WIN_CACHE.clear()
    _WIN_CACHE[key] = out
    return out


@router.get("/{wid}/rathole")
def rathole(wid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Studi kasus rathole (H1–H3): fase 1 validasi ECD ⓥ vs ECD terukur, fase 2 zona rathole tanpa ECD terukur."""
    return rathole_analyze(db, _well(db, wid))
