"""Baca ulang RPM & torque dari arsip file mentah dan perbarui HANYA dua kanal itu di ts_data / depth_data (lihat rotary.py).

Data lama di-ingest sebelum pemilihan kanal & satuan ada. Kanal lain, MW, survey, PPFG, dan catatan file tidak disentuh.
Dipanggil dari `python -m app.cli fix-rotary`; tanpa --apply hanya melaporkan apa yang akan berubah."""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import engine
from ..models import IngestFile, Well
from .parser import EXCEL_EXT, EmptyFile, canonicalize, iter_files, parse_bytes

TITLES = ("RPM dari kanal lain", "RPM mati di file ini", "Torque dari kanal lain", "Torque mati di file ini", "Torque berisi ft·lb")
COLS = ("rpm", "torque")


def _update(well_id: int, record: int, basis: str, df: pd.DataFrame) -> int:
    table, key, typ = ("ts_data", "ts", "timestamptz") if basis == "time" else ("depth_data", "md", "double precision")
    cols = [c for c in COLS if c in df]           # kanal yang tidak ada di file tidak disentuh
    out = df[[key, *cols]].copy()
    if basis == "time":
        out[key] = out[key].dt.strftime("%Y-%m-%d %H:%M:%S.%f+00")
    raw = engine.raw_connection()
    try:
        pg = raw.driver_connection
        with pg.cursor() as cur:
            cur.execute(f"CREATE TEMP TABLE tmp_rot (k {typ}, {', '.join(f'{c} double precision' for c in cols)}) ON COMMIT DROP")
            with cur.copy("COPY tmp_rot FROM STDIN WITH (FORMAT csv, NULL '')") as cp:
                cp.write(out.to_csv(index=False, header=False, na_rep=""))
            cur.execute("CREATE INDEX ON tmp_rot (k)")
            cur.execute("ANALYZE tmp_rot")
            rng = ""
            args: list = [well_id, record]
            if basis == "time":                  # batas waktu: hanya chunk yang relevan yang dibuka
                rng, args = " AND t.ts BETWEEN %s AND %s", [*args, df[key].min().to_pydatetime(), df[key].max().to_pydatetime()]
            cur.execute(f"UPDATE {table} t SET {', '.join(f'{c} = x.{c}' for c in cols)} FROM tmp_rot x WHERE t.well_id = %s AND t.record = %s"
                        f"{rng} AND t.{key} = x.k AND ({' OR '.join(f't.{c} IS DISTINCT FROM x.{c}' for c in cols)})", args)
            n = cur.rowcount
        pg.commit()
        return n
    finally:
        raw.close()


def fix_well(db: Session, well: Well, apply: bool = False) -> list[dict]:
    """Satu dict per file Rec 01 / 02 yang RPM / torque-nya perlu diubah: {file, record, basis, notes, rows}."""
    s = get_settings()
    known = {(f.filename, f.record, f.basis): f for f in db.scalars(
        select(IngestFile).where(IngestFile.well_id == well.id, IngestFile.record.in_((1, 2))).order_by(IngestFile.id))}
    todo, seen = [], set()
    for p in sorted(Path(s.upload_dir).joinpath(well.name).glob("*")):
        if not p.is_file() or p.suffix.lower() in EXCEL_EXT:
            continue
        for name, b in iter_files(p.name, p.read_bytes()):
            if name in seen or not any(k[0] == name for k in known):
                continue
            seen.add(name)
            todo.append((name, b))
    order = {k[0]: f.id for k, f in known.items()}
    out = [{"file": n, "missing": True} for n in sorted({k[0] for k in known} - seen)]
    for name, b in sorted(todo, key=lambda x: order[x[0]]):       # urutan ingest: file terakhir menang
        try:
            pt = canonicalize(parse_bytes(name, b), s.source_tz)
        except EmptyFile:
            continue
        notes = [t for t in pt.notes if t[1] in TITLES]
        rec = known.get((name, pt.record, pt.basis))
        if not notes or rec is None or not set(COLS) & set(pt.data):
            continue
        n = None
        if apply:
            n = _update(well.id, pt.record, pt.basis, pt.data)
            rec.mapped = {**(rec.mapped or {}), **{c: pt.mapped[c] for c in COLS if c in pt.mapped}}
            rec.qc = [*(q for q in rec.qc or [] if q.get("title") not in TITLES),
                      *({"level": a, "title": t, "text": x} for a, t, x in notes)]
            db.commit()
        out.append({"file": name, "record": pt.record, "basis": pt.basis, "notes": [f"{t}: {x}" for _, t, x in notes], "rows": n})
    return out
