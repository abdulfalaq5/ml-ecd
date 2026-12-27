"""Ingest: parse -> kanonik -> QC -> simpan (COPY) + catat lineage di ingest_files."""
from __future__ import annotations

import hashlib
import io
import logging
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..core import depth_ref
from ..core.data import load_survey, refresh_mw_hole
from ..db import engine
from ..models import CHANNELS, AuditLog, IngestFile, MudWeight, PPFGRow, PPFGVersion, Survey, Well
from .parser import EXCEL_EXT, EmptyFile, ParsedTable, canonicalize, iter_files, mnemonics, parse_bytes
from . import ecd_fill
from .ppfg_excel import read_ppfg_excel

log = logging.getLogger("ingest")

REQUIRED_RIG = ["bit_depth", "hole_depth", "hookload", "spp", "flow_in", "rpm", "torque", "wob", "rop"]
CRITICAL_RIG = ["bit_depth", "hole_depth", "flow_in"]          # tanpa ini file time-based hampir tidak berguna
LABEL = {"bit_depth": "bit depth", "hole_depth": "hole depth", "flow_in": "flow in", "hookload": "hookload", "spp": "SPP",
         "rpm": "RPM", "torque": "torque", "wob": "WOB", "rop": "ROP", "ecd": "ECD terukur", "mud_dens_in": "mud density in",
         "block_pos": "block position", "active_pit": "active pit", "flow_out_pct": "flow out %", "trip_tank": "trip tank",
         "gain_loss": "gain/loss", "anp": "annular pressure", "actc": "activity code"}


def _copy_upsert(table: str, key_cols: list[str], df: pd.DataFrame, mode: str) -> int:
    """COPY ke tabel temp lalu INSERT .. ON CONFLICT (append: DO NOTHING, replace: DO UPDATE)."""
    if df.empty:
        return 0
    cols = list(df.columns)
    buf = io.StringIO()
    out = df.copy()
    for c in cols:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%Y-%m-%d %H:%M:%S.%f+00")
    out.to_csv(buf, index=False, header=False, na_rep="")
    buf.seek(0)
    collist = ", ".join(cols)
    upd = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in key_cols)
    conflict = "DO NOTHING" if mode == "append" or not upd else f"DO UPDATE SET {upd}"
    raw = engine.raw_connection()
    try:
        pg = raw.driver_connection
        with pg.cursor() as cur:
            cur.execute(f"CREATE TEMP TABLE tmp_ingest (LIKE {table} INCLUDING DEFAULTS) ON COMMIT DROP")
            with cur.copy(f"COPY tmp_ingest ({collist}) FROM STDIN WITH (FORMAT csv, NULL '')") as cp:
                while chunk := buf.read(1 << 20):
                    cp.write(chunk)
            cur.execute(f"INSERT INTO {table} ({collist}) SELECT {collist} FROM tmp_ingest "
                        f"ON CONFLICT ({', '.join(key_cols)}) {conflict}")
            n = cur.rowcount
        pg.commit()
        return n
    finally:
        raw.close()


def qc_checks(pt: ParsedTable, well: Well) -> list[dict]:
    df = pt.data
    out: list[dict] = []

    def add(level, title, txt):
        out.append({"level": level, "title": title, "text": txt})

    for lvl, title, txt in pt.notes:
        add(lvl, title, txt)
    if pt.record in (1, 2):
        present = [c for c in REQUIRED_RIG if c in df and df[c].notna().any()]
        miss = [c for c in REQUIRED_RIG if c not in present]
        if pt.record == 1:
            crit = [c for c in CRITICAL_RIG if c not in present]
            if crit:
                add("error", "Kanal kunci tidak terbaca",
                    f"{', '.join(LABEL.get(c, c) for c in crit)} tidak ditemukan → hole depth / state operasi / ECD ⓥ tidak bisa "
                    "dihitung. Kemungkinan nama kanal belum dikenal (lihat 'Tag tidak dipetakan'); kirim contoh file ke admin.")
            if miss:
                add("warn", "Fitur wajib model", "tidak tersedia/kosong: " + ", ".join(miss))
            else:
                add("ok", "Fitur wajib model", "semua tersedia: " + ", ".join(present))
            read = [f"{LABEL.get(k, k)} ← {v}" for k, v in pt.mapped.items()]
            add("info", "Kanal terbaca", "; ".join(read) if read else "tidak ada")
            if pt.basis == "time" and "ts" in df and len(df):
                now = pd.Timestamp.now(tz="UTC")
                if df["ts"].max() > now + pd.Timedelta(minutes=30):
                    add("warn", "Waktu di masa depan",
                        f"data sampai {df['ts'].max().tz_convert(get_settings().display_tz):%Y-%m-%d %H:%M} WIB (lebih dari sekarang). "
                        "Kemungkinan zona waktu file salah: upload ulang dengan pilihan zona waktu yang benar (mode replace).")
        if "actc" in df and df["actc"].notna().any() and (df["actc"].fillna(0) == 0).all():
            add("warn", "ACTC = 0 di seluruh file", "operating state diturunkan dari flow, RPM, bit vs hole depth, block")
        for c in ("active_pit", "gain_loss", "flow_out_pct"):
            if pt.record == 1 and (c not in df or df[c].isna().all()):
                add("warn", f"{c} kosong", "deteksi loss/influx terbatas untuk file ini")
        if pt.basis == "time" and len(df) > 2:
            dt = df["ts"].diff().dt.total_seconds().dropna()
            med = float(dt.median()) if len(dt) else 0
            gaps = dt[dt > 300]
            add("ok" if gaps.empty else "warn", "Sampling & gap",
                f"median {med:.0f} dtk; gap > 5 mnt: {len(gaps)}" + (f" (terpanjang {gaps.max() / 60:.0f} mnt)" if len(gaps) else ""))
        rng = mnemonics()["ranges"]
        for c, (lo, hi) in rng.items():
            if c in df:
                v = df[c].dropna()
                bad = int(((v < lo) | (v > hi)).sum())
                if bad:
                    add("warn", f"Outlier {c}", f"{bad} titik di luar {lo}–{hi} (di-flag, tidak dibuang)")
        if pt.record == 2:
            n = int(df["ecd"].notna().sum()) if "ecd" in df else 0
            add("ok" if n else "warn", "Label ECD", f"{n} titik ECD valid" if n else "ECD kosong → hanya ECD prediksi ⓥ untuk run ini")
    if pt.record == 3:
        add("ok", "PPFG", f"{len(df)} baris; kolom: " + ", ".join(k for k in ("pp", "sfg", "fg_min", "fg_max") if k in df))
        if "formation" not in df or df["formation"].isna().all():
            add("warn", "FORMATION kosong", "menunggu formation tops")
    if pt.record == 4:
        add("ok" if len(df) else "warn", "Mud weight", f"{len(df)} baris MW > 0")
    if pt.record == 7:
        add("ok" if len(df) else "warn", "Survey", f"{len(df)} stasiun")
    wid = pt.raw["WID"].dropna().astype(str).str.strip() if "WID" in pt.raw else pd.Series(dtype=str)
    wid = wid[~wid.isin({"", "-999.25", "nan"})]
    if len(wid):
        w = wid.mode().iloc[0]
        if w not in (well.aliases or []) and w != well.name:
            add("warn", "WID berbeda", f"WID file = {w}; disimpan ke sumur {well.name} (alias ditambahkan)")
    if pt.unmapped:
        add("info", "Tag tidak dipetakan", ", ".join(pt.unmapped[:20]) + (" …" if len(pt.unmapped) > 20 else ""))
    return out


def _range(pt: ParsedTable):
    df = pt.data
    if pt.basis == "time" and "ts" in df and len(df):
        return df["ts"].min().to_pydatetime(), df["ts"].max().to_pydatetime(), None, None
    if "md" in df and len(df):
        return None, None, float(df["md"].min()), float(df["md"].max())
    return None, None, None, None


def store(db: Session, well: Well, pt: ParsedTable, sha: str, user: str, mode: str,
          ppfg_approved: bool = False) -> IngestFile:
    t0, t1, d0, d1 = _range(pt)
    rec = IngestFile(well_id=well.id, filename=pt.filename, sha256=sha, record=pt.record, basis=pt.basis,
                     fmt=pt.fmt, rows=len(pt.data), t_start=t0, t_end=t1, d_start=d0, d_end=d1,
                     mapped=pt.mapped, unmapped=pt.unmapped, qc=qc_checks(pt, well), uploaded_by=user)
    db.add(rec)
    db.flush()
    df = pt.data
    if pt.record in (1, 2):
        cols = [c for c in CHANNELS if c in df]
        out = df[(["ts"] if pt.basis == "time" else ["md"]) + cols].copy()
        out.insert(0, "record", pt.record)
        out.insert(0, "well_id", well.id)
        if pt.basis == "time":
            if mode == "replace" and t0:
                db.execute(text("DELETE FROM ts_data WHERE well_id=:w AND record=:r AND ts BETWEEN :a AND :b"),
                           {"w": well.id, "r": pt.record, "a": t0, "b": t1})
                db.commit()
            rec.rows = _copy_upsert("ts_data", ["well_id", "record", "ts"], out, mode)
        else:
            rec.rows = _copy_upsert("depth_data", ["well_id", "record", "md"], out, "replace")
    elif pt.record == 3 and pt.basis == "time":
        rec.status = "skipped"  # PPFG acuan = Rec 03 basis depth; versi time-based tidak dipakai
        rec.qc = [*rec.qc, {"level": "info", "title": "Rec 03 basis waktu", "text": "dilewati; PPFG memakai file basis depth"}]
    elif pt.record == 3:
        from ..core.ppfg_input import approve_version, new_version
        ver = new_version(db, well.id, user, f"import {pt.filename}", rec.id)
        keep = [c for c in ("md", "tvd", "pp", "sfg", "fg_min", "fg_max", "shmax", "obg", "formation") if c in df]
        rows = df[keep].replace({np.nan: None}).to_dict("records")
        db.bulk_insert_mappings(PPFGRow, [{**r, "version_id": ver.id} for r in rows])
        if ppfg_approved:
            approve_version(db, ver, user, notes=f"{ver.notes} · approved di sumber", how="ppfg_approve_source")
        rec.qc = [*rec.qc, {"level": "info", "title": f"PPFG v{ver.version} {ver.status}",
                            "text": "langsung dipakai untuk margin (approved di sumber)" if ppfg_approved else
                            "draft: approve di Formasi & FG agar dipakai untuk margin & alert"}]
    elif pt.record == 4:
        db.execute(delete(MudWeight).where(MudWeight.well_id == well.id))
        keep = [c for c in ("md", "tvd", "mw", "remark") if c in df]
        rows = df[keep].replace({np.nan: None}).to_dict("records")
        db.bulk_insert_mappings(MudWeight, [{**r, "well_id": well.id, "file_id": rec.id} for r in rows])
    elif pt.record == 7:
        db.execute(delete(Survey).where(Survey.well_id == well.id))
        keep = [c for c in ("md", "tvd", "inc", "azi", "dls") if c in df]
        rows = df[keep].replace({np.nan: None}).to_dict("records")
        db.bulk_insert_mappings(Survey, [{**r, "well_id": well.id, "file_id": rec.id} for r in rows])
        moved = remap_tvd(db, well.id, df)
        if moved:
            rec.qc = [*rec.qc, {"level": "info", "title": "MW / PPFG dipetakan ulang TVD → MD",
                                "text": "memakai survey ini: " + ", ".join(moved)}]
    else:
        rec.status = "skipped"
        if pt.record == 8:      # klien 19 Des: Rec 08 (GR / resistivity realtime) dibaca di Casing Readiness
            rec.qc = [*rec.qc, {"level": "info", "title": "Rec 08 (log realtime)",
                                "text": "dilewati di sini; upload di Wellbore Quality & Casing Readiness → Upload log (GR / resistivity per kedalaman)"}]
    # simpan alias WID
    if "WID" in pt.raw:
        wid = pt.raw["WID"].dropna().astype(str).str.strip()
        wid = wid[~wid.isin({"", "-999.25", "nan"})]
        if len(wid):
            w = wid.mode().iloc[0]
            if w != well.name and w not in (well.aliases or []):
                well.aliases = [*(well.aliases or []), w]
    if pt.record == 1 and pt.basis == "time" and not db.scalar(select(func.count()).select_from(MudWeight)
                                                                  .where(MudWeight.well_id == well.id)):
        rec.qc = [*rec.qc, {"level": "warn", "title": "Mud weight belum ada",
                            "text": "ECD ⓥ belum bisa dihitung untuk sumur ini. Isi MW manual di Data & Upload → Mud weight, "
                                    "atau upload file MW (Rec 04)."}]
    if pt.record == 1 and pt.basis == "time" and rec.t_start is not None:
        db.flush()
        refresh_mw_hole(db, well.id, rec.t_start)
    db.add(AuditLog(username=user, action="ingest",
                    detail=f"{well.name}: {pt.filename} Rec {pt.record:02d} {pt.basis} {rec.rows} baris"))
    db.commit()
    return rec


class WrongWell(ValueError):
    """Identitas di file (header WELL / WID) milik sumur lain."""


def _key(s: str) -> str:
    """'GW-339' = 'GW339'; keterangan dalam kurung diabaikan ('MINA02223 (3D-33D)')."""
    return re.sub(r"[^A-Z0-9]", "", re.sub(r"\(.*?\)", "", s or "").upper())


def _file_ids(pt: ParsedTable) -> list[str]:
    """Identitas sumur di file, paling dipercaya dulu: header WELL tanpa nama rig ('BDSI-19/MINA-2223' → 'MINA-2223'),
    lalu WID. WID sering berisi nama RIG, jadi hanya cadangan."""
    ids = []
    hw = str(pt.header.get("WELL", "") or "")
    if hw:
        ids.append(hw.rsplit("/", 1)[-1])
    if "WID" in pt.raw:
        v = pt.raw["WID"].dropna().astype(str).str.strip()
        v = v[~v.isin({"", "-999.25", "nan"})]
        if len(v):
            ids.append(v.mode().iloc[0])
    return [i for i in ids if _key(i)]


def check_well(db: Session, well: Well, pt: ParsedTable) -> None:
    """Tolak file milik sumur lain (Rec 01 GW-339 pernah masuk ke MINA-2223). Identitas yang tidak dikenal = boleh."""
    names = lambda w: {_key(x) for x in [w.name, *(w.aliases or [])]} - {""}  # noqa: E731
    mine = names(well)
    others = list(db.scalars(select(Well).where(Well.id != well.id)))
    for fid in _file_ids(pt):
        if _key(fid) in mine:
            return
        hit = next((w for w in others if _key(fid) in names(w)), None)
        if hit:
            raise WrongWell(f"DITOLAK: file ini milik sumur {hit.name} ('{fid.strip()}'), bukan {well.name}. Tidak ada data yang "
                            f"disimpan. Pilih sumur {hit.name} lalu upload lagi; bila '{fid.strip()}' hanya nama rig, minta Admin "
                            "upload dengan centang 'File memang untuk sumur ini'.")


def ingest_bytes(db: Session, well: Well, filename: str, content: bytes, user: str, mode: str = "append",
                 force: bool = False, source_tz: str | None = None, ppfg_approved: bool = False,
                 allow_other_well: bool = False) -> list[dict]:
    """source_tz: zona waktu kolom waktu tanpa offset (default WIB dari setting; Navita, SLB, dan Halliburton memakai
    WIB/UTC+7 menurut klien 28 Nov; 'UTC' hanya untuk file yang ditulis dalam UTC). Kolom waktu yang membawa offset (Z, +07:00) selalu dibaca sesuai offset-nya."""
    settings = get_settings()
    results = []
    span = []                      # rentang data Rec 01 time-based baru → acuan trip otomatis
    updir = Path(settings.upload_dir) / well.name
    updir.mkdir(parents=True, exist_ok=True)
    (updir / Path(filename).name).write_bytes(content)  # arsip file mentah
    for name, b in iter_files(filename, content):
        sha = hashlib.sha256(b).hexdigest()
        old = db.scalar(select(IngestFile).where(IngestFile.well_id == well.id, IngestFile.sha256 == sha))
        if old and force:
            db.delete(old)  # proses ulang (mis. setelah perbaikan parser)
            db.flush()
        elif old:
            results.append({"file": name, "status": "duplicate", "message": "sudah pernah di-upload"})
            continue
        try:
            pt = read_ppfg_excel(name, b, load_survey(db, well.id)) if name.lower().endswith(EXCEL_EXT) else None
            if pt is None:
                pt = canonicalize(parse_bytes(name, b), source_tz or settings.source_tz)
            if not allow_other_well:
                check_well(db, well, pt)
            _depth_label_check(db, well, pt)
            _depth_ref_check(db, well, pt)
            if ecd_fill.is_ecd_fill(pt):
                pt = ecd_fill.prepare(db, well, pt)      # ASCII SLB / MWD tanpa bit depth → hanya ECD ke Rec 02
            elif pt.basis == "time" and pt.record == 1 and ("bit_depth" not in pt.data or pt.data["bit_depth"].isna().all()):
                # klien 28 Des: file SLB tanpa bit depth dulu tetap masuk Rec 01 dan bercampur dengan baris Navita
                raise ValueError("DITOLAK: bit depth tidak ditemukan, jadi data waktu ini tidak bisa dipakai (kanal tidak dikenal: "
                                 + (", ".join(pt.unmapped[:12]) or "—") + "). Tidak ada data yang disimpan; kirim contoh file ke admin.")
            rec = store(db, well, pt, sha, user, "append" if getattr(pt, "fill_ecd", False) else mode, ppfg_approved)
            if rec.record == 1 and rec.basis == "time" and rec.status != "skipped" and rec.t_start is not None:
                span += [rec.t_start, rec.t_end or rec.t_start]
            if allow_other_well:
                db.add(AuditLog(username=user, action="ingest_other_well", detail=f"{well.name}: {name} · {', '.join(_file_ids(pt))}"))
                db.commit()
            results.append({"file": name, "status": rec.status, "record": rec.record, "basis": rec.basis,
                            "fmt": rec.fmt, "rows": rec.rows, "qc": rec.qc, "id": rec.id})
        except WrongWell as e:
            db.rollback()
            db.add(AuditLog(username=user, action="ingest_rejected", detail=f"{well.name}: {name}: {e}"[:500]))
            db.commit()
            results.append({"file": name, "status": "rejected", "message": str(e)})
        except EmptyFile as e:
            db.rollback()
            results.append({"file": name, "status": "skipped", "message": str(e)})
        except Exception as e:  # noqa: BLE001  laporkan per file, lanjut file berikutnya
            db.rollback()
            log.exception("ingest gagal %s", name)
            results.append({"file": name, "status": "error", "message": str(e)})
    if span and settings.trip_refs_auto:
        from ..core.trip_refs import auto_save_async   # klien 25 Des: trip selesai → acuan trip berikutnya
        auto_save_async(well.id, min(span), max(span))
    return results


def _depth_label_check(db: Session, well: Well, pt: ParsedTable) -> None:
    """Rec 04 / 07 berbasis depth dengan DEPTH '.m' yang dikonversi ×3,28: bila nilai mentahnya justru cocok dengan
    kedalaman sumur yang sudah ada (hole depth realtime / survey), header salah label → dibaca sebagai ft.
    (BEKA 00257, 9 Des: MW Rec 04 DEPTH '.m' 0–1.780,5 = hole depth 1.798 ft & survey CP 1.781 ft → tadinya jadi 5.842.)
    PPFG (Rec 03) tidak dicek: profilnya memang bisa jauh lebih dalam dari lubang saat ini."""
    fac = getattr(pt, "index_factor", 1.0)
    if pt.basis != "depth" or pt.record not in (4, 7) or fac == 1.0 or "md" not in pt.data or pt.data["md"].dropna().empty:
        return
    ref = db.execute(text("SELECT greatest((SELECT max(hole_depth) FROM ts_data WHERE well_id=:w AND hole_depth < 40000),"
                          " (SELECT max(md) FROM survey WHERE well_id=:w))"), {"w": well.id}).scalar()
    if not ref or ref < 100:
        return
    raw_max = float(pt.data["md"].max()) / fac
    if 0.8 * ref <= raw_max <= 1.25 * ref and float(pt.data["md"].max()) > 2 * ref:
        pt.data["md"] = pt.data["md"] / fac
        pt.notes.append(("warn", "Satuan DEPTH salah label", f"header menulis DEPTH dalam meter, tetapi kedalaman maks {raw_max:,.0f} "
                         f"cocok dengan kedalaman sumur ini ({ref:,.0f} ft) → dibaca sebagai ft (tidak dikonversi)"))


def _has_md_col(pt: ParsedTable) -> bool:
    """Kolom MD terpisah (MDPPFG / MD PPFG) ada dan terisi: DEPTH tidak perlu ditebak."""
    for c, n in zip(pt.curves[1:], pt.raw.columns[1:]):
        if re.sub(r"[^A-Z]", "", c.mnem.upper()) in ("MDPPFG", "MD", "MEASUREDDEPTH"):
            v = pd.to_numeric(pt.raw[n], errors="coerce")
            if (v > -999).any():
                return True
    return False


def _depth_ref_check(db: Session, well: Well, pt: ParsedTable) -> None:
    """Rec 03 / 04 yang kolom DEPTH-nya berisi TVD dipetakan ke MD lewat survey (lihat core/depth_ref.py)."""
    if pt.basis != "depth" or pt.record not in (3, 4) or "md" not in pt.data or pt.data.empty:
        return
    sv = load_survey(db, well.id)
    known = pt.mapped.get("depth_ref")          # Excel PPFG (ppfg_excel.py): acuan kedalaman sudah pasti dari judul kolom
    if known == "TVD" and len(sv) < 2:
        pt.notes.append(("warn", "Survey belum ada", "kedalaman file ini TVD dan belum bisa diubah ke MD: sementara disimpan apa "
                         "adanya. Dipetakan otomatis saat survey (Rec 07) di-upload. Jangan di-approve dulu."))
        return
    ref = known or depth_ref.detect(pt.record, pt.data, sv, _has_md_col(pt))
    if ref == "MD":
        return
    pt.mapped = {**pt.mapped, "depth_ref": ref}
    if ref == "?":
        pt.notes.append(("warn", "DEPTH mungkin TVD", "kolom TVD sama dengan DEPTH dan MD kosong, survey sumur belum ada: sementara "
                         "dibaca sebagai MD. Diperiksa ulang otomatis saat survey di-upload."))
        return
    top, end = float(pt.data["md"].max()), float(sv["md"].max())
    pt.data = depth_ref.to_md(pt.record, pt.data, sv)
    extra = (f" Di bawah survey terakhir ({end:,.0f} ft MD) posisi MD adalah perkiraan dari inklinasi terakhir."
             if pt.data["md"].max() > end + 1 else "")
    if known == "TVD":
        pt.notes.append(("info", "TVD diubah ke MD", f"lewat survey: TVD maks {top:,.0f} ft → MD maks {pt.data['md'].max():,.0f} ft.{extra}"))
        return
    pt.notes.append(("warn", "DEPTH berisi TVD", f"kolom DEPTH berisi TVD (maks {top:,.0f} ft), bukan MD → dipetakan ke MD lewat survey "
                     f"(maks {pt.data['md'].max():,.0f} ft MD).{extra}"))


def remap_tvd(db: Session, well_id: int, sv: pd.DataFrame) -> list[str]:
    """Survey baru: petakan ulang MW / PPFG yang sumbernya TVD, dan periksa file yang tadinya belum bisa diputuskan.
    Baris yang sudah diubah manual (tanpa file_id) tidak disentuh. Tidak commit."""
    out = []
    files = db.scalars(select(IngestFile).where(IngestFile.well_id == well_id, IngestFile.record.in_((3, 4)),
                                                IngestFile.basis == "depth")).all()
    for fl in files:
        ref = (fl.mapped or {}).get("depth_ref")
        if ref not in ("TVD", "?"):
            continue
        if fl.record == 4:
            sets = [(MudWeight, MudWeight.file_id == fl.id, {"well_id": well_id, "file_id": fl.id},
                     ("md", "tvd", "mw", "remark"), "MW")]
        else:
            vers = db.scalars(select(PPFGVersion).where(PPFGVersion.well_id == well_id, PPFGVersion.source_file_id == fl.id)).all()
            sets = [(PPFGRow, PPFGRow.version_id == v.id, {"version_id": v.id},
                     ("md", "tvd", "pp", "sfg", "fg_min", "fg_max", "shmax", "obg", "formation"), f"PPFG v{v.version}") for v in vers]
        for model, cond, keys, cols, label in sets:
            rows = db.execute(select(*[getattr(model, c) for c in cols]).where(cond).order_by(model.md)).all()
            df = pd.DataFrame(rows, columns=list(cols))
            if df.empty:
                continue
            if ref == "?":
                ref = depth_ref.detect(fl.record, df, sv)
                fl.mapped = {**fl.mapped, "depth_ref": ref}
            if ref != "TVD":
                break
            new = depth_ref.to_md(fl.record, df, sv)
            db.execute(delete(model).where(cond))
            db.bulk_insert_mappings(model, [{**r, **keys} for r in new.astype(object).where(new.notna(), None).to_dict("records")])
            fl.d_start, fl.d_end = float(new["md"].min()), float(new["md"].max())
            out.append(f"{label} (maks {fl.d_end:,.0f} ft MD)")
    return out


def get_or_create_well(db: Session, name: str) -> Well:
    name = name.strip()
    w = db.scalar(select(Well).where(Well.name == name))
    if w:
        return w
    for cand in db.scalars(select(Well)):
        if name in (cand.aliases or []):
            return cand
    w = Well(name=name, aliases=[])
    db.add(w)
    db.commit()
    return w
