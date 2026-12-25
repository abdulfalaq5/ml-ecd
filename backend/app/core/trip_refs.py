"""Acuan trip Paningal (klien 25 Des): garis pick-up (TOH) / slack-off (TIH) trip yang sudah selesai disimpan otomatis ke
`tnd_refs` (fmt "paningal") dan diberi nomor per arah dan ukuran lubang (TOH#1, TIH#1, TIH#2 …), supaya "gambar terakhir
menjadi model untuk trip berikutnya" (mis. wiper trip ke shoe TOH#1 → TIH#1 → ganti BHA HO / tricone TIH#2 → TOH#2)."""
from __future__ import annotations

import logging
import threading
from datetime import timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import sections as sec

log = logging.getLogger("trip_refs")
FMT = "paningal"
AUTO_MIN_STANDS = 5               # trip pendek (< 5 stand) bukan road map
AUTO_EDGE = timedelta(minutes=30)  # trip yang berakhir < 30 mnt sebelum ujung data bisa masih berjalan
START_EDGE = timedelta(minutes=10)  # trip yang mulai di ujung awal rentang bisa terpotong
MAX_TRIP_REFS = 300
MD_MAX, KLB_MAX = 40000.0, 2000.0
SKIP_LABELS = {"casing"}           # casing / liner run bukan acuan trip DP / BHA
_BULAN = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")


def clean_points(points) -> list[list[float]]:
    """[MD ft, klb] diurutkan MD; MD ganda → nilai terakhir; NaN / di luar rentang wajar dibuang."""
    d = {}
    for p in points or []:
        if len(p) != 2 or not all(isinstance(v, (int, float)) and v == v for v in p):
            continue
        if 0 <= p[0] <= MD_MAX and 0 <= p[1] <= KLB_MAX:
            d[round(float(p[0]), 1)] = round(float(p[1]), 2)
    return [list(x) for x in sorted(d.items())]


def _wib(iso: str) -> str:
    t = pd.Timestamp(iso).tz_convert("Asia/Jakarta")
    return f"{t.day} {_BULAN[t.month - 1]} {t:%H:%M}"


def ref_name(m: dict) -> str:
    """'TOH#1 17.5" · 21 Des 05:41 · 1.651 → 504 ft'."""
    h = m.get("hole_size")
    hole = f' {h:g}"' if h else ""
    no = f"#{m['no']}" if m.get("no") else ""
    rng = f" · {m['md_from']:,.0f} → {m['md_to']:,.0f} ft".replace(",", ".") if m.get("md_from") is not None and m.get("md_to") is not None else ""
    return f"{m['dir']}{no}{hole} · {_wib(m['start'])}{rng}"


def number(metas: list[dict]) -> list[int]:
    """Nomor urut per (arah, ukuran lubang) menurut jam mulai; trip yang dihapus (deleted) tidak dihitung."""
    out = [0] * len(metas)
    seen: dict = {}
    for i in sorted(range(len(metas)), key=lambda i: metas[i]["start"]):
        m = metas[i]
        if m.get("deleted"):
            continue
        k = (m["dir"], m.get("hole_size"))
        seen[k] = seen.get(k, 0) + 1
        out[i] = seen[k]
    return out


def overlaps(a: dict, b: dict) -> bool:
    """Trip yang sama: searah dan rentang waktunya tumpang tindih ≥ 50% dari yang lebih pendek (end kosong = jam mulai sama)."""
    if a["dir"] != b["dir"]:
        return False
    a0, b0 = pd.Timestamp(a["start"]), pd.Timestamp(b["start"])
    if not a.get("end") or not b.get("end"):
        return abs(a0 - b0) <= timedelta(minutes=1)
    a1, b1 = pd.Timestamp(a["end"]), pd.Timestamp(b["end"])
    short = min(a1 - a0, b1 - b0)
    return min(a1, b1) > max(a0, b0) and (min(a1, b1) - max(a0, b0)) >= short * 0.5


def pick_auto(trips: list[dict], stands: list[dict], a, b, data_lo, data_hi, existing: list[dict]) -> list[tuple[dict, list]]:
    """Trip selesai & utuh dalam rentang [a, b] yang belum tersimpan → [(meta dasar, titik)]. existing = meta acuan trip
    yang ada (termasuk yang dihapus pengguna: tidak dibuat ulang)."""
    a, b, lo, hi = (pd.Timestamp(x) for x in (a, b, data_lo, data_hi))
    out = []
    for tr in trips:
        if tr.get("label") in SKIP_LABELS or tr.get("stands", 0) < AUTO_MIN_STANDS:
            continue
        t0, t1 = pd.Timestamp(tr["start"]), pd.Timestamp(tr["end"])
        if (t0 - a < START_EDGE and a > lo) or b - t1 < AUTO_EDGE:
            continue                                  # terpotong di awal rentang, atau bisa berlanjut / masih berjalan
        meta = {"dir": tr["dir"], "start": t0.isoformat(), "end": t1.isoformat(), "md_from": tr.get("md_from"), "md_to": tr.get("md_to")}
        if any(overlaps(meta, e) for e in existing):
            continue
        pts = clean_points([[s["md"], s["hk_base"]] for s in stands
                            if s.get("trip") == tr["trip"] and s.get("dir") == tr["dir"] and s.get("hk_base") is not None])
        if len(pts) >= 2:
            out.append((meta, pts))
    return out


def hole_for(sections, meta: dict, pts: list) -> float | None:
    md = max(p[0] for p in pts) if pts else None
    row = sec.section_at(sections, md, pd.Timestamp(meta["start"])) or {}
    return row.get("hole_size")


def renumber(db: Session, well_id: int) -> None:
    from ..models import TndRef
    rows = db.scalars(select(TndRef).where(TndRef.well_id == well_id, TndRef.fmt == FMT)).all()
    metas = [dict(r.meta or {}) for r in rows]
    for r, m, k in zip(rows, metas, number(metas)):
        if m.get("deleted"):
            continue
        m["no"] = k
        name = ref_name(m)
        if r.name != name or (r.meta or {}).get("no") != k:
            r.name, r.meta = name, m
            if r.curves:
                r.curves = [{**r.curves[0], "label": name}, *r.curves[1:]]


def upsert(db: Session, well, meta: dict, pts: list, user: str, auto: bool, replace: bool = True):
    """Simpan / ganti satu acuan trip, lalu nomori ulang. Kembali (TndRef, diganti?)."""
    from ..models import TndRef
    rows = db.scalars(select(TndRef).where(TndRef.well_id == well.id, TndRef.fmt == FMT)).all()
    old = next((r for r in rows if overlaps(meta, r.meta or {})), None)
    if old is not None and not replace:
        return old, False
    m = {"kind": "trip", **meta, "hole_size": hole_for(well.sections, meta, pts), "md_min": pts[0][0], "md_max": pts[-1][0],
         "n": len(pts), "auto": auto}
    curve = {"kind": "ref", "op": meta["dir"], "ff": None, "ff_csg": None, "label": ref_name(m), "pts": pts}
    if old is not None:
        old.name, old.curves, old.meta, old.hole_size = curve["label"], [curve], m, m["hole_size"]
        r = old
    else:
        if sum(1 for x in rows if not (x.meta or {}).get("deleted")) >= MAX_TRIP_REFS:
            raise ValueError(f"Maksimal {MAX_TRIP_REFS} acuan trip per sumur; hapus yang lama dulu")
        r = TndRef(well_id=well.id, name=curve["label"], fmt=FMT, hole_size=m["hole_size"], curves=[curve], meta=m, offsets={},
                   created_by=user)
        db.add(r)
    db.flush()
    renumber(db, well.id)
    return r, old is not None


def existing_metas(db: Session, well_id: int) -> list[dict]:
    from ..models import TndRef
    return [r.meta or {} for r in db.scalars(select(TndRef).where(TndRef.well_id == well_id, TndRef.fmt == FMT)).all()]


def auto_save(db: Session, well, res: dict, a, b, data_lo, data_hi) -> int:
    """Dari hasil analisis trip satu rentang: simpan trip selesai yang belum ada. Kembali jumlah tersimpan."""
    from ..models import AuditLog
    picks = pick_auto(res.get("trips") or [], res.get("stands") or [], a, b, data_lo, data_hi, existing_metas(db, well.id))
    n = 0
    for meta, pts in picks:
        try:
            r, _ = upsert(db, well, meta, pts, "otomatis", auto=True, replace=False)
        except ValueError:
            break
        db.add(AuditLog(username="otomatis", action="tnd_trip_ref", detail=f"{well.name}: {r.name} ({len(pts)} stand, otomatis)"[:500]))
        n += 1
    if n:
        db.commit()
    return n


def auto_save_range(well_id: int, t0, t1) -> int:
    """Sesudah ingest data time-based: analisis trip di rentang data baru (maks. 14 hari terakhir) dan simpan otomatis."""
    from ..db import SessionLocal
    from ..models import Well
    from . import trips as tp
    from .data import load_time, time_range
    with SessionLocal() as db:
        w = db.get(Well, well_id)
        lo, hi = time_range(db, well_id)
        if w is None or lo is None:
            return 0
        b = min(pd.Timestamp(t1), pd.Timestamp(hi))
        a = max(pd.Timestamp(t0) - timedelta(hours=12), pd.Timestamp(lo), b - timedelta(days=14))
        if b <= a:
            return 0
        df = load_time(db, well_id, a.to_pydatetime(), b.to_pydatetime(), bucket_s=2, channels=["hookload", "bit_depth", "hole_depth", "flow_in"])
        if df.empty:
            return 0
        hmax = float(df["hole_depth"].max()) if "hole_depth" in df and df["hole_depth"].notna().any() else None
        row = sec.section_at(w.sections, hmax, b) or {}
        res = tp.analyze(df, shoe_md=row.get("shoe_md") or w.shoe_md, unit="auto")
        from ..models import TripLabel
        tp.apply_labels(res["trips"], [{"dir": x.dir, "start": x.start, "end": x.end, "label": x.label}
                                       for x in db.scalars(select(TripLabel).where(TripLabel.well_id == well_id))])
        return auto_save(db, w, res, a, b, lo, hi)


def auto_save_async(well_id: int, t0, t1) -> None:
    def job():
        try:
            n = auto_save_range(well_id, t0, t1)
            if n:
                log.info("acuan trip otomatis: sumur %s, %s trip", well_id, n)
        except Exception:  # noqa: BLE001
            log.exception("acuan trip otomatis gagal (sumur %s)", well_id)
    threading.Thread(target=job, name="trip-refs", daemon=True).start()
