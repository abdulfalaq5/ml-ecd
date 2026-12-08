"""Login akun lokal (bcrypt + JWT) dan pembatasan per peran (docs Bab 10.2, Lampiran H F3/F4)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AuditLog, User

# Dua peran saja (klien 2 Des): Admin mengubah langsung tanpa approval; User melihat, melapor, melabel, upload, edit MW.
ROLES = {"admin": "Admin", "user": "User"}

_ADMIN, _ALL = {"admin"}, {"admin", "user"}
PERM = {
    "upload": _ALL,
    "event_label": _ALL,
    "mw_edit": _ALL,
    "report": _ALL,
    "report_delete": _ADMIN,
    "qc_signoff": _ADMIN,
    "event_review": _ADMIN,
    "ppfg_edit": _ADMIN,
    "ppfg_approve": _ADMIN,
    "mw_rule": _ADMIN,
    "threshold_edit": _ADMIN,
    "model_train": _ADMIN,
    "model_gate": _ADMIN,
    "model_promote": _ADMIN,
    "users": _ADMIN,
    "well_edit": _ALL,          # klien 5 Des: User boleh membuat/mengubah sumur & rig (mis. ganti peran)
    "well_delete": _ADMIN,      # hapus sumur/rig beserta datanya
    "upload_other_well": _ADMIN,
}

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def check_pw(pw: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), h.encode())
    except ValueError:
        return False


def make_token(user: User) -> str:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(hours=s.token_hours)
    return jwt.encode({"sub": user.username, "role": user.role, "exp": exp}, s.secret_key, algorithm="HS256")


def current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesi tidak valid atau kedaluwarsa")
    u = db.scalar(select(User).where(User.username == data.get("sub")))
    if not u or not u.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Akun tidak aktif")
    return u


def require(perm: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in PERM[perm]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Peran {ROLES.get(user.role, user.role)} tidak berhak ({perm})")
        return user
    return dep


def audit(db: Session, user: str, action: str, detail: str = "") -> None:
    db.add(AuditLog(username=user, action=action, detail=detail))


def migrate_roles(db: Session) -> None:
    """Peran lama (viewer, rto, drilling_eng, …) → user. Admin tetap; tidak ada yang naik menjadi admin otomatis."""
    db.execute(update(User).where(User.role.notin_(list(ROLES))).values(role="user"))
    db.commit()


def bootstrap_admin(db: Session) -> None:
    s = get_settings()
    if not db.scalar(select(User).where(User.username == s.admin_username)):
        db.add(User(username=s.admin_username, full_name="Administrator", role="admin",
                    password_hash=hash_pw(s.admin_password)))
        db.commit()
