"""Logo laporan (klien 17 Des): tampil di pojok judul Casing Readiness dan slide PowerPoint; bisa diganti kapan saja.

Hanya PNG / JPEG (dicek dari isi file, bukan nama): SVG bisa berisi skrip. Disimpan di tabel settings key 'logo' sebagai
data URL (≤ 500 KB) supaya ikut backup database."""
from __future__ import annotations

import base64
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Setting, User
from ..security import audit, current_user, require

router = APIRouter(prefix="/api/branding", tags=["branding"])
KEY = "logo"
MAX_BYTES = 500_000


def sniff(b: bytes) -> str | None:
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if b.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


@router.get("/logo")
def get_logo(db: Session = Depends(get_db), _: User = Depends(current_user)):
    s = db.get(Setting, KEY)
    return s.value if s and s.value and s.value.get("data_url") else None


@router.post("/logo")
async def put_logo(file: UploadFile = File(...), db: Session = Depends(get_db), u: User = Depends(require("threshold_edit"))):
    b = await file.read()
    if len(b) > MAX_BYTES:
        raise HTTPException(400, f"Logo maksimal {MAX_BYTES // 1000} KB")
    mime = sniff(b)
    if not mime:
        raise HTTPException(400, "Logo harus PNG atau JPG")
    v = {"data_url": f"data:{mime};base64,{base64.b64encode(b).decode()}", "filename": (file.filename or "logo")[:120],
         "by": u.username, "at": datetime.now(timezone.utc).isoformat()}
    s = db.get(Setting, KEY) or Setting(key=KEY)
    s.value, s.status, s.proposed_by, s.approved_by = v, "active", u.username, u.username
    db.merge(s)
    audit(db, u.username, "logo_update", f"{v['filename']} ({len(b) // 1000} KB)")
    db.commit()
    return v


@router.delete("/logo")
def delete_logo(db: Session = Depends(get_db), u: User = Depends(require("threshold_edit"))):
    s = db.get(Setting, KEY)
    if s:
        db.delete(s)
        audit(db, u.username, "logo_delete", (s.value or {}).get("filename", ""))
        db.commit()
    return {"ok": True}
