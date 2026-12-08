"""Pengaturan: threshold alert & parameter detektor (admin, langsung berlaku), audit log."""
import math

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..anomaly.detectors import DEFAULTS as DET_DEFAULTS
from ..config import get_settings
from ..core.alerts import DEFAULT_THRESHOLDS
from ..db import get_db
from ..models import AuditLog, Setting, User
from ..security import audit, current_user, require

router = APIRouter(prefix="/api/settings", tags=["settings"])
KEYS = {"thresholds": DEFAULT_THRESHOLDS, "detectors": DET_DEFAULTS}


def sout(key: str, s: Setting | None) -> dict:
    d = KEYS[key]
    return {"key": key, "defaults": d, "value": {**d, **((s.value or {}) if s else {})},
            "updated_by": (s.approved_by or s.proposed_by) if s else "",
            "updated_at": s.updated_at.isoformat() if s and s.updated_at else None}


@router.get("/{key}")
def get(key: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    if key not in KEYS:
        raise HTTPException(404, "Pengaturan tidak ada")
    return sout(key, db.get(Setting, key))


class ValueIn(BaseModel):
    value: dict


def _num(k: str, v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise HTTPException(400, f"{k}: harus angka") from None
    if not math.isfinite(x):
        raise HTTPException(400, f"{k}: harus angka")
    return x


def _apply(db: Session, key: str, new: dict, user: str, action: str) -> dict:
    """Langsung berlaku; nilai lama → baru tercatat di audit log."""
    s = db.get(Setting, key) or Setting(key=key, value={})
    old = {**KEYS[key], **(s.value or {})}
    diff = [f"{k} {old[k]:g} → {v:g}" for k, v in new.items() if old[k] != v]
    s.value, s.proposed, s.status, s.proposed_by, s.approved_by = {**old, **new}, None, "active", user, user
    db.merge(s)
    audit(db, user, action, "; ".join(diff) or "tidak ada nilai yang berubah")
    db.commit()
    return sout(key, db.get(Setting, key))


@router.put("/{key}")
def put(key: str, body: ValueIn, db: Session = Depends(get_db), u: User = Depends(require("threshold_edit"))):
    if key not in KEYS:
        raise HTTPException(404, "Pengaturan tidak ada")
    clean = {k: _num(k, v) for k, v in body.value.items() if k in KEYS[key] and v not in (None, "")}
    if not clean:
        raise HTTPException(400, "Tidak ada parameter yang dikenali")
    return _apply(db, key, clean, u.username, f"{key}_update")


@router.post("/{key}/reset")
def reset(key: str, db: Session = Depends(get_db), u: User = Depends(require("threshold_edit"))):
    if key not in KEYS:
        raise HTTPException(404, "Pengaturan tidak ada")
    return _apply(db, key, {k: float(v) for k, v in KEYS[key].items()}, u.username, f"{key}_reset")


@router.get("/system/info")
def system(_: User = Depends(current_user)):
    s = get_settings()
    return {"resample_s": s.resample_s, "flow_min_gpm": s.flow_min_gpm, "source_tz": s.source_tz,
            "display_tz": s.display_tz, "watch_enabled": s.watch_enabled, "watch_interval_s": s.watch_interval_s,
            "inbox_dir": s.inbox_dir, "ai_enabled": bool(s.anthropic_api_key.strip()), "ai_model": s.ai_model}


@router.get("/audit/log")
def audit_log(limit: int = 200, db: Session = Depends(get_db), _: User = Depends(require("users"))):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return [{"ts": r.ts.isoformat(), "username": r.username, "action": r.action, "detail": r.detail} for r in rows]
