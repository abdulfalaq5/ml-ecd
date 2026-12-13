"""Impor massal dari baris perintah.

  docker compose exec backend python -m app.cli import /data/inbox/"PDSI 53.2" --well "PDSI 53.2"
  docker compose exec backend python -m app.cli scan
  docker compose exec backend python -m app.cli fix-rotary [--well "KB 579"] [--apply]
"""
import argparse
from pathlib import Path

from .db import SessionLocal, init_db
from .ingest.service import get_or_create_well, ingest_bytes
from .ingest.watcher import scan_once

EXT = {".las", ".csv", ".zip", ".txt"}


def main():
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    im = sub.add_parser("import")
    im.add_argument("path")
    im.add_argument("--well", required=True)
    im.add_argument("--mode", default="append", choices=["append", "replace"])
    im.add_argument("--force", action="store_true", help="proses ulang file yang sudah pernah di-ingest")
    im.add_argument("--allow-other-well", action="store_true", help="terima file yang WELL/WID-nya milik sumur lain")
    sub.add_parser("scan")
    fr = sub.add_parser("fix-rotary", help="baca ulang RPM & torque dari arsip file mentah (tanpa --apply: laporan saja)")
    fr.add_argument("--well")
    fr.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    init_db()
    if a.cmd == "scan":
        for r in scan_once():
            print(r)
        return
    if a.cmd == "fix-rotary":
        from sqlalchemy import select

        from .ingest.refix import fix_well
        from .models import AuditLog, Well
        with SessionLocal() as db:
            for w in db.scalars(select(Well).order_by(Well.id)).all():
                if a.well and w.name != a.well:
                    continue
                res = fix_well(db, w, a.apply)
                if miss := sum(1 for r in res if r.get("missing")):
                    print(f"{w.name} | {miss} file tanpa arsip mentah di folder sumur ini: tidak diperiksa", flush=True)
                for r in (r for r in res if not r.get("missing")):
                    print(f"{w.name} | {r['file']} | Rec {r['record']:02d} {r['basis']} | {' ; '.join(r['notes'])} | {r['rows']} baris", flush=True)
                n = sum(r.get("rows") or 0 for r in res)
                if a.apply and n:
                    db.add(AuditLog(username="cli", action="fix_rotary", detail=f"{w.name}: RPM & torque dibaca ulang, {n} baris"))
                    db.commit()
        return
    p = Path(a.path)
    files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.suffix.lower() in EXT)
    with SessionLocal() as db:
        w = get_or_create_well(db, a.well)
        for f in files:
            for r in ingest_bytes(db, w, f.name, f.read_bytes(), "cli", a.mode, force=a.force, allow_other_well=a.allow_other_well):
                print(f"{f.name}: {r.get('status')} rec={r.get('record')} rows={r.get('rows')} {r.get('message', '')}")


if __name__ == "__main__":
    main()
