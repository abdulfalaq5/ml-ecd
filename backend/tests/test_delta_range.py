import numpy as np
import pandas as pd

from app.core.analysis import delta_ecd_range


def test_range_uses_measured_ecd_pumps_on_only():
    idx = pd.date_range("2026-09-17", periods=8, freq="30s", tz="UTC")
    df = pd.DataFrame({"ecd": [15.0, 11.0, 11.2, 11.8, 18.0, 10.0, np.nan, 12.5], "mw": 10.0,
                       "state": ["DRILL_ROT"] * 5 + ["STATIC", "DRILL_ROT", "DRILL_ROT"]}, index=idx)
    r = delta_ecd_range(df, idx[1], idx[6])      # di luar rentang, pompa mati, dan tanpa PWD tidak ikut; 18,0 = lonjakan
    assert r == {"med": 1.2, "max": 1.8, "max_ts": idx[3].isoformat(), "n": 3, "n_spike": 1}


def test_range_without_pwd_is_none():
    idx = pd.date_range("2026-09-17", periods=2, freq="30s", tz="UTC")
    assert delta_ecd_range(pd.DataFrame({"ecd": np.nan, "mw": 10.0, "state": "DRILL_ROT"}, index=idx), idx[0], idx[1]) is None
