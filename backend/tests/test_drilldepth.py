"""Profil per kedalaman dari data time-based (core/drilldepth.py): hanya saat mengebor, glitch hole depth diabaikan."""
import numpy as np
import pandas as pd

from app.core import drilldepth as dd


def _frame():
    ts = pd.date_range("2026-12-01", periods=3600, freq="10s", tz="UTC")
    hd = np.minimum(1000 + np.arange(3600) * (60 / 360) * 1.0, 1400.0)   # 60 ft/jam = 1/6 ft per 10 s
    hd = hd.copy()
    hd[1800:2160] = hd[1799]                                            # 1 jam sirkulasi di dasar (tidak bertambah)
    hd[2160:] = hd[2160:] - (hd[2160] - hd[1799])
    bit = hd.copy()
    hd[500] = 315064.0                                                   # glitch
    df = pd.DataFrame({"hole_depth": hd, "bit_depth": bit, "flow_in": 550.0, "rop": 60.0, "ecd": 10.2, "rpm": 60.0, "wob": 8.0}, index=ts)
    df.loc[ts[3000]:, "flow_in"] = 0.0                                   # pompa mati: tidak dihitung
    return df


def test_rop_by_depth_from_time_data():
    p = dd.from_frame(_frame(), 1000, 1500, step=5.0)
    assert len(p) > 50
    assert p["md"].max() < 1400 and p["md"].min() >= 1000                # glitch 315.064 ft diabaikan
    assert np.allclose(p["rop"], 60.0)                                    # median kanal ROP Navita
    assert p["ecd"].iloc[0] == 10.2
    # rop_calc memasukkan waktu di dasar: bin tempat sirkulasi 1 jam jauh lebih lambat
    assert p["rop_calc"].min() < 10 and np.nanmedian(p["rop_calc"]) > 40


def test_empty_frame():
    assert dd.from_frame(pd.DataFrame(), 0, 100).empty
