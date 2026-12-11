"""TD default casing map: abaikan lonjakan depth (GW339), terima lubang nyata yang ditolak filter (KOTABATAK)."""
import numpy as np
import pandas as pd
import pytest

from app.routers.casing import current_mw, td_from


def _df(hole, bit=None, flow=600.0, start="2026-11-01", gap_at=None):
    hole = np.asarray(hole, dtype=float)
    idx = pd.date_range(start, periods=len(hole), freq="1min", tz="UTC")
    if gap_at:
        idx = idx[:gap_at].append(idx[gap_at:] + pd.Timedelta("19h"))
    return pd.DataFrame({"hole_depth": hole, "bit_depth": hole if bit is None else bit, "flow_in": flow}, index=idx)


def test_depth_shift_ignored():
    drill = np.linspace(5000, 5651, 800)
    df = _df(np.concatenate([drill, np.full(300, 9909.0), np.full(300, 5500.0)]))
    assert td_from(df) == pytest.approx(5651, abs=1)


def test_real_drilling_after_gap_accepted():
    """Sesudah jeda data pompa masih mati di sampel pertama → filter macet di 142 ft."""
    hole = np.concatenate([np.full(60, 142.0), np.full(60, 1784.0), np.linspace(1784, 2126, 400)])
    flow = np.concatenate([np.full(120, 0.0), np.full(400, 600.0)])
    assert td_from(_df(hole, flow=flow, gap_at=60)) == pytest.approx(2126, abs=1)


def test_empty():
    assert td_from(_df([np.nan, np.nan])) is None


def _mw(md, mw, changes):
    m = pd.DataFrame({"md": md, "mw": mw})
    m.attrs["changes"] = pd.DataFrame([{"ts": pd.Timestamp(t, tz="UTC"), "mw": v, "hole_md": h} for t, v, h in changes],
                                      columns=["ts", "mw", "hole_md"])
    return m


def test_mw_default_depth_table_newer_than_time_entry():
    m = _mw([0, 3724, 3970, 4845], [10.2, 8.7, 8.8, 9.3], [("2026-08-06 07:00", 8.7, 3723.0)])
    assert current_mw(m, 4962, 4962) == 9.3


def test_mw_default_time_entry_still_active():
    m = _mw([0, 5340, 5650.5], [8.7, 10.2, 10.3], [("2026-11-16 05:00", 9.0, 5652.0), ("2026-11-18 21:15", 10.0, 5536.0)])
    assert current_mw(m, 5652, 5652) == 10.0
    assert current_mw(_mw([], [], [("2026-11-16 05:00", 9.0, None)]), None, None) == 9.0
    assert current_mw(_mw([0, 100], [8.6, 8.8], []), 50, 50) == 8.6
