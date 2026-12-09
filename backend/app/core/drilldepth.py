"""Data time-based Navita (Rec 01/02) → profil per kedalaman lubang baru (klien 10 Des: ROP "smooth" dari Navita).

Hanya sampel saat MENGEBOR yang dipakai: pompa hidup, bit di dasar (|hole depth − bit depth| ≤ 2 ft), dan hole depth
bertambah dalam 2 menit terakhir (bukan sirkulasi / reaming di dasar). Hole depth = maksimum berjalan (glitch: lompatan
> 100 ft dalam satu sampel diabaikan). Tiap sampel dimasukkan ke bin kedalaman `step` ft sesuai hole depth saat itu.

Per bin:
  rop       = median kanal ROP Navita selama mengebor bin itu (IROP, halus);
  rop_calc  = footage bin / waktu bit di dasar dengan pompa hidup (termasuk berhenti di dasar, tanpa connection);
  ecd       = median ECD terukur saat mengebor (Rec 02, atau ECD di template Rec 01);
  flow, rpm, wob = median; t = waktu pertama bin dibor.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from .data import load_time

ON_BOTTOM_FT = 2.0
PUMP_ON_GPM = 50.0
PROGRESS_S = 120.0
MAX_DT_S = 60.0
GLITCH_FT = 100.0


def window(db: Session, wid: int, a: float, b: float):
    """Waktu pertama hole depth melewati a dan b (ditambah 1 jam) dari Rec 01."""
    t0 = db.scalar(text("SELECT min(ts) FROM ts_data WHERE well_id=:w AND record=1 AND hole_depth > :a AND hole_depth < 40000"), {"w": wid, "a": a})
    t1 = db.scalar(text("SELECT min(ts) FROM ts_data WHERE well_id=:w AND record=1 AND hole_depth >= :b AND hole_depth < 40000"), {"w": wid, "b": b})
    if t1 is None:
        t1 = db.scalar(text("SELECT max(ts) FROM ts_data WHERE well_id=:w AND record=1"), {"w": wid})
    return t0, (t1 + pd.Timedelta(hours=1)) if t1 is not None else None


def from_frame(df: pd.DataFrame, a: float, b: float, step: float = 5.0) -> pd.DataFrame:
    cols = ["md", "rop", "rop_calc", "ecd", "flow", "rpm", "wob", "t", "n"]
    if df.empty or "hole_depth" not in df or df["hole_depth"].notna().sum() < 3:
        return pd.DataFrame(columns=cols)
    d = df.copy()
    hd = d["hole_depth"].where(d["hole_depth"] < 40000)
    run = hd.ffill().cummax()
    jump = hd - run.shift().fillna(hd)
    hd = hd.where(~(jump > GLITCH_FT))                      # glitch hole depth (mis. 315.064 ft)
    d["hd"] = hd.ffill().cummax()
    dt = d.index.to_series().diff().dt.total_seconds().clip(upper=MAX_DT_S).fillna(0)
    on_bottom = (d["hd"] - d.get("bit_depth", np.nan)).abs() <= ON_BOTTOM_FT
    pumps = d.get("flow_in", pd.Series(np.nan, index=d.index)).fillna(0) > PUMP_ON_GPM
    grow = d["hd"].diff().fillna(0) > 0
    last_grow = pd.Series(np.where(grow, d.index.astype("int64") // 10**9, np.nan), index=d.index).ffill()
    progressing = (d.index.astype("int64") // 10**9 - last_grow) <= PROGRESS_S
    drill = on_bottom & pumps & progressing.fillna(False) & (d["hd"] > a) & (d["hd"] <= b)
    if drill.sum() < 3:
        return pd.DataFrame(columns=cols)
    d["bin"] = np.floor(d["hd"] / step) * step + step / 2
    x = d[drill]
    g = x.groupby("bin")
    out = pd.DataFrame({
        "rop": g["rop"].median() if "rop" in x else np.nan,
        "ecd": g["ecd"].median() if "ecd" in x else np.nan,
        "flow": g["flow_in"].median() if "flow_in" in x else np.nan,
        "rpm": g["rpm"].median() if "rpm" in x else np.nan,
        "wob": g["wob"].median() if "wob" in x else np.nan,
        "t": x.assign(_t=x.index).groupby("bin")["_t"].first(),
        "n": g.size(),
    })
    on = d[on_bottom & pumps & (d["hd"] > a) & (d["hd"] <= b)]
    hrs = (dt[on.index].groupby(on["bin"]).sum() / 3600).reindex(out.index)
    out["rop_calc"] = np.where(hrs > 1 / 3600, step / hrs, np.nan)
    out.loc[(out["rop"] <= 0) | (out["rop"] > 2000), "rop"] = np.nan
    out.loc[(out["rop_calc"] > 2000), "rop_calc"] = np.nan
    if out["rop"].isna().all():                               # tanpa kanal ROP: pakai footage / waktu
        out["rop"] = out["rop_calc"]
    return out.reset_index(names="md")[cols]


def profile(db: Session, wid: int, a: float, b: float, step: float = 5.0) -> pd.DataFrame:
    t0, t1 = window(db, wid, a, b)
    if t0 is None or t1 is None:
        return from_frame(pd.DataFrame(), a, b, step)
    df = load_time(db, wid, t0 - pd.Timedelta(minutes=5), t1, bucket_s=10,
                   channels=["hole_depth", "bit_depth", "flow_in", "rop", "ecd", "rpm", "wob"])
    return from_frame(df, a, b, step)
