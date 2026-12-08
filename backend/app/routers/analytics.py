"""Dashboard Analytics (klien 9 Des): ringkasan per sumur untuk 1. Anomali, 2. Persiapan Running Casing, 3. PWD Blackout.

Hanya membaca; detail ada di halaman masing-masing. Periode = N hari terakhir data sumur.
"""
from __future__ import annotations

from datetime import timedelta

import pandas as pd
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..core import tally as tly
from ..core.data import load_time, time_range
from ..db import get_db
from ..models import CasingMap, Event, OhLog, User
from ..security import current_user
from . import casing as cs
from .monitor import _well, incident_summary

router = APIRouter(prefix="/api/wells", tags=["analytics"])

PUMP_ON_GPM = 100.0
GAP_MIN = 10          # ECD terukur hilang ≥ ini (menit) saat pompa hidup = satu periode blackout


def pwd_gaps(df: pd.DataFrame) -> dict:
    """Periode ECD terukur (PWD) kosong saat pompa hidup, dari data per menit."""
    if df.empty or "flow_in" not in df:
        return {"pump_on_h": 0, "missing_h": 0, "pct": None, "gaps": [], "has_ecd": False}
    on = df["flow_in"].fillna(0) > PUMP_ON_GPM
    ecd = df["ecd"] if "ecd" in df else pd.Series(index=df.index, dtype=float)
    miss = on & ecd.isna()
    step_h = 1 / 60
    gaps = []
    run = (miss != miss.shift()).cumsum()
    for _k, seg in df[miss].groupby(run[miss]):
        a, b = seg.index[0], seg.index[-1]
        mins = (b - a).total_seconds() / 60 + 1
        if mins >= GAP_MIN:
            bd = seg["bit_depth"].dropna() if "bit_depth" in seg else pd.Series(dtype=float)
            gaps.append({"start": a.isoformat(), "end": b.isoformat(), "minutes": round(mins),
                         "md_from": round(float(bd.min())) if len(bd) else None, "md_to": round(float(bd.max())) if len(bd) else None})
    gaps.sort(key=lambda g: -g["minutes"])
    pump_h = float(on.sum()) * step_h
    miss_h = float(miss.sum()) * step_h
    return {"pump_on_h": round(pump_h, 1), "missing_h": round(miss_h, 1), "pct": round(miss_h / pump_h * 100) if pump_h else None,
            "n_gaps": len(gaps), "gaps": gaps[:5], "has_ecd": bool(ecd.notna().any()),
            "ecd_last": ecd.dropna().index[-1].isoformat() if ecd.notna().any() else None,
            "data_last": df.index[-1].isoformat()}


@router.get("/{wid}/analytics")
def summary(wid: int, days: int = Query(3, ge=1, le=7), db: Session = Depends(get_db), u: User = Depends(current_user)):
    w = _well(db, wid)
    lo, hi = time_range(db, w.id)
    out: dict = {"well": w.name, "days": days, "data_end": hi.isoformat() if hi else None}
    # 1. anomali
    try:
        inc = incident_summary(wid, days, db, u)
    except Exception as e:  # noqa: BLE001
        inc = {"empty": True, "error": str(e)}
    if inc.get("empty"):
        out["anomaly"] = {"empty": True}
    else:
        g = inc["incidents"]
        out["anomaly"] = {"empty": False, "t0": inc["t0"], "t1": inc["t1"], "n_all": inc["n_all"], "n_incidents": len(g),
                          "n_critical": sum(x["level"] == "CRITICAL" for x in g), "n_strong": sum(x["strong"] for x in g),
                          "latest": g[-1] if g else None, "zones": inc["zones"][:3]}
    # 2. persiapan running casing
    maps = db.scalars(select(CasingMap).where(CasingMap.well_id == wid).order_by(CasingMap.updated_at.desc())).all()
    n_logs = db.scalar(select(func.count()).select_from(OhLog).where(OhLog.well_id == wid)) or 0
    ts = w.tallies or []
    out["casing"] = {"open_hole": cs.defaults(db, w), "n_maps": len(maps), "n_logs": n_logs,
                     "latest": {"id": maps[0].id, "title": maps[0].title, "updated_at": maps[0].updated_at.isoformat() if maps[0].updated_at else None,
                                "zones": [{"title": z.get("title"), "a": z.get("a"), "b": z.get("b"), "color": z.get("color"), "has_rec": bool(z.get("rec"))} for z in maps[0].zones or []]} if maps else None,
                     "casing_tallies": [tly.summary(t) for t in ts if t.get("kind") == "casing"],
                     "n_drill_tallies": sum((t.get("kind") or "drill") == "drill" for t in ts)}
    # 3. PWD blackout
    if hi is None:
        out["blackout"] = {"empty": True}
    else:
        t0 = max(hi - timedelta(days=days), lo)
        df = load_time(db, wid, t0, hi, bucket_s=60, channels=["flow_in", "bit_depth", "ecd"])
        n_ev = db.scalar(select(func.count()).select_from(Event).where(Event.well_id == wid)) or 0
        ecd_any = db.scalar(text("SELECT max(ts) FROM ts_data WHERE well_id=:w AND ecd IS NOT NULL"), {"w": wid})
        out["blackout"] = {"empty": False, "t0": t0.isoformat(), "t1": hi.isoformat(), **pwd_gaps(df), "n_events": n_ev,
                           "ecd_last_any": ecd_any.isoformat() if ecd_any else None}
    return out
