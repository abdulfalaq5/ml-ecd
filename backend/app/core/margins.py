"""Margin terhadap PPFG approved (docs Bab 8.1).

margin ke FG  = FG_min − ECD (di bit dan titik FG_min terendah open hole shoe→hole depth)
margin ke PP = ECD − max(PP, SFG) di bit (usulan, menunggu Geomechanics)
margin statis = MW − max(PP, SFG) di kedalaman MD sekarang (bit; bit di dalam casing → dasar lubang). Klien 25 Des:
                "margin SFG mengikuti depth MD saja sesuai PPFG … yang maksimum kan sudah lewat" (dulu terburuk di open hole)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import interp


def lower_bound(ppfg: pd.DataFrame) -> pd.Series:
    return ppfg[["pp", "sfg"]].max(axis=1, skipna=True)


def open_hole_extremes(ppfg: pd.DataFrame, shoe_md: float | None, hole_md: float) -> dict:
    if ppfg.empty or hole_md is None or np.isnan(hole_md):
        return {"fg_min": None, "fg_min_md": None, "lower_max": None, "lower_max_md": None}
    top = shoe_md if shoe_md is not None else hole_md
    seg = ppfg[(ppfg["md"] >= top) & (ppfg["md"] <= hole_md)]
    if seg.empty:
        # tanpa open hole (shoe kosong / di bawah lubang): nilai di kedalaman lubang, diinterpolasi seperti nilai di bit.
        # Dulu baris PPFG terdekat: BEKA 0259 17 Des SFG 9,58 @ 498,76 ft vs 9,55 di bit 499 ft → margin statis −0,88 vs −0,85
        row = {"md": float(hole_md)}
        for c in ("fg_min", "pp", "sfg"):
            v = ppfg[["md", c]].dropna() if c in ppfg else pd.DataFrame()
            row[c] = float(np.interp(hole_md, v["md"], v[c])) if len(v) else np.nan
        seg = pd.DataFrame([row])
    out = {"fg_min": None, "fg_min_md": None, "lower_max": None, "lower_max_md": None}
    fg = seg["fg_min"].dropna()
    if len(fg):
        out["fg_min"], out["fg_min_md"] = float(fg.min()), float(seg.loc[fg.idxmin(), "md"])
    lb = lower_bound(seg).dropna()
    if len(lb):
        out["lower_max"], out["lower_max_md"] = float(lb.max()), float(seg.loc[lb.idxmax(), "md"])
    return out


def shoe_series(df: pd.DataFrame, sections, fallback: float | None) -> pd.Series:
    """Shoe casing di atas open hole per baris = shoe_md section yang aktif pada hole depth & waktu baris itu (klien 25 Des:
    Live Monitor dulu memakai shoe sumur tunggal, kosong di BEKA 0259 → open hole hanya di dasar lubang). Shoe lebih dalam
    dari lubang = shoe section berikutnya (belum ada) → fallback."""
    from .sections import section_at
    hole = df["hole_reached"] if "hole_reached" in df else df.get("hole_depth", df["bit_depth"])
    hole = hole.ffill()
    if not sections:
        return pd.Series(fallback, index=df.index, dtype=float)
    key = hole.round(0)
    first_t = pd.Series(df.index, index=df.index).groupby(key).first()
    cache = {}
    for h, t in first_t.items():
        row = section_at(sections, float(h), t) or {}
        s = row.get("shoe_md")
        cache[h] = float(s) if s is not None and s < h else fallback
    return key.map(cache).astype(float)


def add_margins_by_shoe(df: pd.DataFrame, ppfg: pd.DataFrame, shoe: pd.Series, ecd_col: str = "ecd_pred") -> pd.DataFrame:
    """add_margins dengan shoe per baris (dikelompokkan per nilai shoe)."""
    vals = shoe.dropna().unique()
    if len(vals) <= 1 and shoe.notna().all():
        return add_margins(df, ppfg, float(vals[0]) if len(vals) else None, ecd_col)
    parts = [add_margins(df[shoe == v], ppfg, float(v), ecd_col) for v in vals]
    if shoe.isna().any():
        parts.append(add_margins(df[shoe.isna()], ppfg, None, ecd_col))
    return pd.concat(parts).loc[df.index]


def add_margins(df: pd.DataFrame, ppfg: pd.DataFrame, shoe_md: float | None, ecd_col: str = "ecd_pred") -> pd.DataFrame:
    out = df.copy()
    if ppfg.empty:
        for c in ("fg_bit", "lower_bit", "fg_oh", "lower_oh", "lower_oh_md", "lower_md", "margin_up_bit", "margin_up_oh", "margin_low", "margin_static"):
            out[c] = np.nan
        return out
    out["fg_bit"] = interp(out["bit_depth"], ppfg["md"], ppfg["fg_min"])
    out["lower_bit"] = interp(out["bit_depth"], ppfg["md"], lower_bound(ppfg))
    # open hole: hitung per perubahan hole depth (murah)
    hole = out.get("hole_depth", out["bit_depth"]).ffill()
    uniq = pd.Series(hole.round(0).unique()).dropna()
    cache = {h: open_hole_extremes(ppfg, shoe_md, h) for h in uniq}
    key = hole.round(0)
    out["fg_oh"] = key.map(lambda h: cache.get(h, {}).get("fg_min") if pd.notna(h) else None).astype(float)
    out["lower_oh"] = key.map(lambda h: cache.get(h, {}).get("lower_max") if pd.notna(h) else None).astype(float)
    out["lower_oh_md"] = key.map(lambda h: cache.get(h, {}).get("lower_max_md") if pd.notna(h) else None).astype(float)
    ecd = out[ecd_col]
    out["margin_up_bit"] = out["fg_bit"] - ecd
    out["margin_up_oh"] = out["fg_oh"] - ecd
    out["margin_low"] = ecd - out["lower_bit"]
    # batas bawah di MD sekarang: di bit; bit di dalam casing (tripping) → formasi terbuka terdekat = dasar lubang
    cased = (out["bit_depth"] < shoe_md - 1) & (hole > shoe_md) if shoe_md is not None else pd.Series(False, index=out.index)
    out["lower_md"] = out["lower_bit"].where(~cased, interp(hole, ppfg["md"], lower_bound(ppfg)))
    out["margin_static"] = out["mw"] - out["lower_md"].fillna(out["lower_bit"])
    return out
