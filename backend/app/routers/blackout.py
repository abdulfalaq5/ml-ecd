"""Simulasi PWD blackout + uji massal (halaman 'Simulasi PWD Blackout'). Hanya menghitung, tidak mengubah data."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..core import blackout as bk
from ..db import get_db
from ..models import Event, User
from ..security import current_user
from .monitor import _t, _well

router = APIRouter(prefix="/api/wells", tags=["blackout"])


def event_window(db: Session, wid: int, event_id: int, pre_event_min: int, post_event_min: int):
    e = db.get(Event, event_id)
    if not e or e.well_id != wid:
        raise HTTPException(404, "Event tidak ada di sumur ini")
    on = pd.Timestamp(e.onset)
    return e, on - pd.Timedelta(minutes=pre_event_min), on + pd.Timedelta(minutes=post_event_min)


@router.get("/{wid}/blackout")
def simulate(wid: int, t0: str | None = None, t1: str | None = None, event_id: int | None = None,
             pre_event_min: int = Query(30, ge=0, le=720), post_event_min: int = Query(120, ge=5, le=2880),
             pre_min: int = Query(60, ge=0, le=720), post_min: int = Query(60, ge=0, le=720),
             tol: float = Query(0.2, gt=0, le=2), db: Session = Depends(get_db), _: User = Depends(current_user)):
    w = _well(db, wid)
    ev = None
    if event_id:
        ev, a, b = event_window(db, wid, event_id, pre_event_min, post_event_min)
    else:
        a, b = _t(t0), _t(t1)
        if not a or not b:
            raise HTTPException(400, "Isi awal & akhir blackout, atau pilih event")
    try:
        r = bk.simulate(db, w, a, b, pre_min, post_min, tol)
    except ValueError as e:
        raise HTTPException(400, str(e))
    r.pop("frame", None)
    if ev:
        r["event"] = {"id": ev.id, "onset": ev.onset.isoformat(), "category": ev.category, "level": ev.level, "md": ev.md,
                      "review_status": ev.review_status}
    return r


@router.get("/{wid}/blackout/sweep")
def sweep(wid: int, t0: str | None = None, t1: str | None = None, length_h: float = Query(6, gt=0, le=bk.MAX_WINDOW_H),
          step_h: float = Query(2, gt=0, le=48), tol: float = Query(0.2, gt=0, le=2),
          db: Session = Depends(get_db), _: User = Depends(current_user)):
    w = _well(db, wid)
    try:
        return bk.sweep(db, w, _t(t0), _t(t1), length_h, step_h, tol)
    except ValueError as e:
        raise HTTPException(400, str(e))
