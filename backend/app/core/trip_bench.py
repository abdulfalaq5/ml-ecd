"""Acuan historis rig untuk Trip Performance (klien 10 Des, mengikuti SLB "Rig_Section_P75 / P25").

SLB membandingkan median trip yang sedang dilihat dengan persentil performa rig itu sendiri di section yang sama
(banyak sumur). Di sini: semua sumur dengan rig yang sama (atau sumur itu sendiri bila rig belum diisi) → semua
stand/joint trip seluruh riwayat → per (ukuran lubang × satuan × arah × cased/open):
  acuan P75 : joint/jam P75, in-slip P25, moving P25  (25% terbaik, seperti SLB)
  acuan P50 : median ketiganya (performa normal rig)
Kurang dari MIN_N stand → dilonggarkan ke semua ukuran lubang; masih kurang → tidak ada acuan (pakai data periode).

Riwayat dihitung per jendela 7 hari pada grid tetap dan di-cache (TripBenchCache); jendela terakhir sumur aktif
dihitung ulang saat data baru masuk. Ukuran lubang & shoe per stand dari tabel section pada kedalaman lubang saat itu.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Rig, TripBenchCache, Well
from . import sections as sec
from . import trips as tp
from .data import load_time, time_range

VERSION = "2"   # 19 Des: syarat trip 3 stand + stand POOH dari dasar → acuan rig dihitung ulang
WINDOW = timedelta(days=7)
GRID0 = datetime(2020, 1, 6, tzinfo=timezone.utc)      # Senin: jendela 7 hari pada grid tetap
MIN_N = 30
CHANNELS = ["hookload", "bit_depth", "hole_depth", "flow_in"]


def _sig(w: Well) -> str:
    raw = json.dumps([VERSION, w.sections or [], w.shoe_md], sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _window_stands(db: Session, w: Well, unit: str, a: datetime, b: datetime) -> dict:
    """Stand trip dalam satu jendela → kolom ringkas (t, dir, loc, hole, jph, in, move)."""
    out = {k: [] for k in ("t", "dir", "loc", "hole", "jph", "in_min", "move_min")}
    df = load_time(db, w.id, a, b, bucket_s=2, channels=CHANNELS)
    if df.empty or "hole_depth" not in df:
        return out
    res = tp.analyze(df, unit=unit, max_stands=10**6)
    if not res["stands"]:
        return out
    hd = df["hole_depth"].where(df["hole_depth"] < 40000).ffill().cummax()
    for s in res["stands"]:
        t = pd.Timestamp(s["t"])
        hole = hd.asof(t) if len(hd) else None
        hole = None if hole is None or pd.isna(hole) else float(hole)
        row = sec.section_at(w.sections, hole, t) or {}
        shoe = row.get("shoe_md") or w.shoe_md
        out["t"].append(s["t"])
        out["dir"].append(s["dir"])
        out["loc"].append(None if not shoe else ("cased" if s["md"] <= shoe else "open"))
        out["hole"].append(row.get("hole_size"))
        out["jph"].append(s["jph"])
        out["in_min"].append(s["in_min"])
        out["move_min"].append(s["out_min"])
    return out


def well_stands(db: Session, w: Well, unit: str) -> pd.DataFrame:
    """Semua stand trip satu sumur (dari cache; jendela baru / berubah dihitung dan disimpan)."""
    lo, hi = time_range(db, w.id)
    if lo is None:
        return pd.DataFrame()
    sig = _sig(w)
    cache = {c.w0: c for c in db.scalars(select(TripBenchCache).where(TripBenchCache.well_id == w.id,
                                                                     TripBenchCache.unit == unit))}
    frames, dirty = [], False
    k0 = int((lo - GRID0) // WINDOW)
    a = GRID0 + k0 * WINDOW
    while a < hi:
        b = a + WINDOW
        end = min(b, hi)
        c = cache.get(a)
        if c is None or c.sig != sig or c.data_end < end:
            data = _window_stands(db, w, unit, a, b)
            if c is None:
                c = TripBenchCache(well_id=w.id, unit=unit, w0=a)
                db.add(c)
            c.data_end, c.sig, c.stands = end, sig, data
            dirty = True
        frames.append(pd.DataFrame(c.stands))
        a = b
    if dirty:
        db.commit()
    df = pd.concat([f for f in frames if len(f)], ignore_index=True) if any(len(f) for f in frames) else pd.DataFrame()
    if len(df):
        df["well"] = w.name
    return df


def rig_wells(db: Session, w: Well) -> tuple[str | None, list[Well]]:
    if not w.rig_id:
        return None, [w]
    rig = db.get(Rig, w.rig_id)
    return (rig.name if rig else None), list(db.scalars(select(Well).where(Well.rig_id == w.rig_id).order_by(Well.id)))


def _agg(s: pd.DataFrame, basis: str) -> dict:
    q_hi, q_lo = (.75, .25) if basis == "p75" else (.5, .5)
    j, i, m = s["jph"].dropna(), s["in_min"].dropna(), s["move_min"].dropna()
    r = lambda x, q: None if x.empty else round(float(x.quantile(q)), 2)
    return {"jph": r(j, q_hi), "in_min": r(i, q_lo), "move_min": r(m, q_lo), "n": int(len(s))}


def benchmark(db: Session, w: Well, unit: str, hole_size: float | None, basis: str = "p75") -> dict:
    """Acuan per arah × lokasi untuk satu satuan: {"TIH": {"cased": {...}, "open": {...}}, ..., "info": {...}}."""
    rig, wells = rig_wells(db, w)
    frames = [well_stands(db, x, unit) for x in wells]
    df = pd.concat([f for f in frames if len(f)], ignore_index=True) if any(len(f) for f in frames) else pd.DataFrame()
    out = {"info": {"rig": rig, "wells": [x.name for x in wells], "basis": basis, "unit": unit, "hole_size": hole_size,
                    "n_total": int(len(df))}}
    if df.empty:
        return out
    for d in ("TIH", "TOH"):
        out[d] = {}
        for loc in ("cased", "open"):
            base = df[(df["dir"] == d) & (df["loc"] == loc)]
            same = base[np.isclose(base["hole"].astype(float), hole_size)] if hole_size else base.iloc[0:0]
            if len(same) >= MIN_N:
                out[d][loc] = {**_agg(same, basis), "scope": "section"}
            elif len(base) >= MIN_N:
                out[d][loc] = {**_agg(base, basis), "scope": "all_sections"}
    return out
