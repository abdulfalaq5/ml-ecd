"""Simulasi PWD blackout (tanpa database): uji massal identik dengan kalibrasi produksi pada data yang di-mask."""
import numpy as np
import pandas as pd

from app.core import blackout as bk
from app.ml.pipeline import CAL_TAU_H, calibration_offset


def frame(n=2400, hole=8.5, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-11-20", periods=n, freq="30s", tz="UTC")
    d = pd.DataFrame(index=idx)
    d["state"] = "DRILL_ROT"
    d["flow_in"], d["spp"], d["mw"] = 450.0, 2000.0, 10.0
    d["bit_depth"] = d["hole_depth"] = 5000.0
    d["hole_size"] = hole
    d["ecd_stale"] = False
    model = pd.Series(10.5 + 0.1 * np.sin(np.arange(n) / 50), index=idx)
    bias = 0.3 + 0.1 * np.sin(np.arange(n) / 400)            # bias model berubah pelan
    d["ecd"] = model + bias + rng.normal(0, 0.02, n)
    pr = pd.DataFrame({"ecd_pred": model, "ecd_model": model, "mw": d["mw"]}, index=idx)
    return d, pr


def expected(d, model, s, L):
    """Jalur produksi: kosongkan ECD terukur di [s, s+L], lalu calibration_offset."""
    m = d.copy()
    win = (m.index >= s) & (m.index <= s + L)
    m.loc[win, "ecd"] = np.nan
    off, _ = calibration_offset(m, model)
    return ((model + off) - d["ecd"])[win].to_numpy()


def test_sweep_core_matches_masked_production_calibration():
    d, pr = frame()
    L = pd.Timedelta(hours=3)
    starts = pd.DatetimeIndex([d.index[600], d.index[1500]])
    core = bk.sweep_core(d, pr, starts, L, 0.2)
    assert core["skipped"] == {"tanpa_label": 0, "tanpa_kalibrasi": 0}
    for wi, s in enumerate(starts):
        got = core["err"][core["window"] == wi]
        np.testing.assert_allclose(got, expected(d, pr["ecd_pred"], s, L), atol=1e-12)


def test_offset_frozen_then_decays_inside_blackout():
    d, pr = frame()
    d["ecd"] = pr["ecd_pred"] + 0.3                          # bias konstan, tanpa noise
    L = pd.Timedelta(hours=CAL_TAU_H)
    core = bk.sweep_core(d, pr, pd.DatetimeIndex([d.index[600]]), L, 0.2)
    e, el = core["err"], core["elapsed_min"]
    assert abs(e[0]) < 0.01                                  # awal blackout: offset masih penuh → error ≈ 0
    i = np.argmin(np.abs(el - CAL_TAU_H * 60))
    assert abs(e[i] - (0.3 * np.exp(-1) - 0.3)) < 0.01       # 6 jam: offset tersisa 1/e
    assert np.all(np.diff(e) <= 1e-9)                        # error hanya membesar (offset meluruh)


def test_no_label_before_start_is_skipped_and_hole_change_resets():
    d, pr = frame()
    core = bk.sweep_core(d, pr, pd.DatetimeIndex([d.index[0]]), pd.Timedelta(hours=1), 0.2)
    assert core["skipped"]["tanpa_kalibrasi"] == 1 and not core["windows"]
    d2, pr2 = frame()
    d2.loc[d2.index[700]:, "hole_size"] = 6.125              # section baru di tengah blackout: offset jadi 0
    core = bk.sweep_core(d2, pr2, pd.DatetimeIndex([d2.index[600]]), pd.Timedelta(hours=2), 0.2)
    el = core["elapsed_min"]
    after = core["err"][el > 55]
    rows = np.arange(600, 600 + len(el))[el > 55]            # baris sesudah ukuran lubang berubah (indeks ≥ 700)
    assert rows.min() >= 700
    np.testing.assert_allclose(after, (pr2["ecd_pred"] - d2["ecd"]).to_numpy()[rows], atol=1e-12)


def test_metrics_and_horizon():
    m = bk.metrics([10, 10, 10, 10], [10.1, 9.9, 10.3, 10.0], [9.8] * 4, [10.2] * 4, tol=0.2)
    assert m["n"] == 4 and m["mae"] == 0.125 and m["max_abs"] == 0.3 and m["within_tol_pct"] == 75.0
    assert m["coverage_pct"] == 100.0 and m["bias"] == 0.075
    # error naik linear dengan lama blackout: P90 ≤ 0,2 sampai bin 1–2 jam, lewat di 2–4 jam
    el = np.arange(0, 360, 0.5)
    e = el / 60 * 0.08
    core = {"err": e, "err_raw": e, "err_mw": e + 1, "elapsed_min": el, "window": np.zeros(len(el), int)}
    agg = bk.aggregate(core, 0.2, 6)
    assert [r["bin"] for r in agg["by_elapsed"]][:4] == ["0–15 mnt", "15 mnt–30 mnt", "30 mnt–1 jam", "1 jam–2 jam"]
    assert agg["horizon_min"] == 120
    assert bk.aggregate({**core, "err": e + 0.5}, 0.2, 6)["horizon_min"] == 0
