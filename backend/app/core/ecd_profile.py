"""Profil Depth (klien 26 Des): ECD terukur per kedalaman tidak hanya dari file Rec 02 berbasis depth (di BEKA 0259 terakhir
di-upload 21 Des, berhenti di shoe 1.666 ft), tetapi juga dari Rec 02 berbasis waktu yang rutin di-upload: bacaan PWD
dipetakan ke kedalaman sensor (bit − offset PWD section) dan diringkas per 10 ft, sehingga gambar ikut bertambah setiap
upload. Spike (12–20 ppg di tengah bacaan ±10 ppg) dibuang dengan pembanding median bergulir antar-bin.
Bila tabel MW per kedalaman (Rec 04) kosong, MW digambar sebagai "MW saat dibor": MW berlaku ketika kedalaman itu
pertama kali ditembus (isian MW berbasis waktu)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import get_settings
from .features import stale_ecd_mask

SPIKE_WIN = 11       # bin (110 ft) untuk median pembanding
SPIKE_PPG = 1.0      # beda dari median tetangga lebih dari ini = spike


def despike(md: pd.Series, v: pd.Series, win: int = SPIKE_WIN, tol: float = SPIKE_PPG) -> pd.Series:
    """True = nilai dipakai. Di luar 7–20 ppg selalu dibuang; selain itu dibuang bila menyimpang > tol dari median
    bergulir (terpusat) bin di sekitarnya, diurutkan menurut kedalaman."""
    s = pd.Series(np.asarray(v, float), index=np.asarray(md, float)).sort_index()
    ok = s.between(7, 20)
    ref = s.where(ok).rolling(win, center=True, min_periods=3).median()
    keep = ok & ((s - ref).abs().le(tol) | ref.isna())
    return pd.Series(keep.to_numpy(), index=s.index).reindex(np.asarray(md, float)).fillna(False).astype(bool)


def from_time(df: pd.DataFrame, bin_ft: float = 10.0) -> pd.DataFrame:
    """ECD terukur PWD dari data berbasis waktu per `bin_ft` kedalaman sensor (tepi bawah bin, sama dengan file depth).
    Syarat sama dengan grafik mud weight window realtime: pompa hidup, bit di dasar (< 30 ft), PWD tidak beku.
    `df` sudah melalui add_features (kolom sensor_md, hole_reached)."""
    need = {"ecd", "bit_depth", "flow_in", "sensor_md"}
    if df is None or df.empty or not need <= set(df.columns):
        return pd.DataFrame(columns=["md", "ecd", "n"])
    hole = df["hole_reached"] if "hole_reached" in df else df.get("hole_depth", df["bit_depth"])
    stale = stale_ecd_mask(df).fillna(False).astype(bool)
    ok = df["ecd"].between(7, 20) & ~stale & (df["flow_in"] > get_settings().flow_min_gpm) & ((hole - df["bit_depth"]) < 30)
    d = pd.DataFrame({"ecd": df["ecd"][ok], "md": df["sensor_md"][ok]}).dropna()
    if d.empty:
        return pd.DataFrame(columns=["md", "ecd", "n"])
    g = d.groupby((d["md"] // bin_ft) * bin_ft)["ecd"]
    q = g.agg(ecd="median", n="size").reset_index().rename(columns={"index": "md"})
    q.columns = ["md", "ecd", "n"]
    return q


def mw_drilled(df: pd.DataFrame, bin_ft: float = 10.0) -> pd.DataFrame:
    """MW saat kedalaman itu pertama kali dibor (baris dengan hole_reached naik), per `bin_ft`."""
    if df is None or df.empty or not {"hole_reached", "mw"} <= set(df.columns):
        return pd.DataFrame(columns=["md", "mw"])
    h = df["hole_reached"]
    new = h.diff().gt(0) & df["mw"].notna()
    d = pd.DataFrame({"md": h[new], "mw": df["mw"][new]}).dropna()
    if d.empty:
        return pd.DataFrame(columns=["md", "mw"])
    q = d.groupby((d["md"] // bin_ft) * bin_ft)["mw"].last()
    return pd.DataFrame({"md": q.index.astype(float), "mw": q.to_numpy(float)})


def merge(depth: pd.DataFrame, time: pd.DataFrame) -> pd.DataFrame:
    """Gabung per bin: file depth diutamakan, data waktu mengisi bin yang tidak ada di file depth. Spike dibuang per sumber.
    Hasil: md, ecd, src ('d' = Rec 02 depth, 't' = Rec 02 waktu), urut kedalaman."""
    parts = []
    for src, d in (("d", depth), ("t", time)):
        if d is None or not len(d):
            continue
        d = d[["md", "ecd"]].dropna()
        d = d[despike(d["md"], d["ecd"]).to_numpy()]
        parts.append(d.assign(src=src))
    if not parts:
        return pd.DataFrame(columns=["md", "ecd", "src"])
    out = parts[0]
    for p in parts[1:]:
        out = pd.concat([out, p[~p["md"].isin(out["md"])]])
    return out.sort_values("md").reset_index(drop=True)
