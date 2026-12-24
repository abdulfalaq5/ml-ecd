"""Validasi forecast lookback (klien 19 Des): metrik per horizon, horizon andal, jam potong, penilaian snapshot."""
import numpy as np
import pandas as pd

from app.core import fc_validate as fv


def _e(n=400, err=0.05, persist_err=0.15, seed=0):
    rng = np.random.default_rng(seed)
    lead = np.linspace(1, 240, n)
    y = 10 + rng.normal(0, 0.3, n)
    return pd.DataFrame({"lead": lead, "y": y, "p": y + rng.normal(0, err, n), "persist": y + persist_err, "cut": np.arange(n) % 10})


def test_metrics_and_reliable_horizon():
    rows = fv.metrics(_e())
    assert [r["bin"] for r in rows] == ["0–30 mnt", "30–60 mnt", "1–2 jam", "2–4 jam"]
    r = rows[0]
    assert r["mae"] < r["mae_persist"] and r["within"] > 0.95 and r["r2"] > 0.9 and abs(r["bias"]) < 0.03
    assert fv.reliable_horizon(rows) == 240
    bad = fv.metrics(_e(err=0.4))
    assert fv.reliable_horizon(bad) == 0


def test_reliable_horizon_stops_at_first_failing_bin():
    rows = [{"to_min": 30, "mae": 0.05, "mae_persist": 0.1, "within": 0.95}, {"to_min": 60, "mae": 0.08, "mae_persist": 0.1, "within": 0.85},
            {"to_min": 120, "mae": 0.15, "mae_persist": 0.1, "within": 0.7}, {"to_min": 240, "mae": 0.05, "mae_persist": 0.1, "within": 0.95}]
    assert fv.reliable_horizon(rows, True) == 60 and fv.reliable_horizon(rows) == 60
    rows[1]["mae"] = 0.2
    assert fv.reliable_horizon(rows) == 60 and fv.reliable_horizon(rows, True) == 30


def test_cut_times_need_pwd_before_and_after():
    idx = pd.date_range("2026-12-10", periods=24 * 120, freq="30s", tz="UTC")
    df = pd.DataFrame({"flow_in": 500.0, "ecd": 10.0, "ecd_stale": False}, index=idx)
    df.loc[idx[-int(5 * 120):], "ecd"] = np.nan          # PWD hilang 5 jam terakhir
    y = fv.valid_pwd(df)
    cuts = fv.cut_times(df, y, 1.0, 4.0, warm_h=2)
    assert cuts and cuts[0] >= idx[0] + pd.Timedelta(hours=2)
    assert all(c <= idx[-1] - pd.Timedelta(hours=5) for c in cuts)


def test_score_snapshot():
    t0 = pd.Timestamp("2026-12-10T00:00Z")
    idx = pd.date_range(t0, periods=4 * 120, freq="30s", tz="UTC")
    y = pd.Series(10.0, index=idx)
    series = {"t": [t.isoformat() for t in idx], "ecd": [10.05] * len(idx)}
    sc = fv.score_snapshot(series, t0, y, 10.3, 4.0)
    assert sc is not None and abs(sc["mae"] - 0.05) < 1e-6 and abs(sc["mae_persist"] - 0.3) < 1e-6
    assert fv.score_snapshot(series, t0, y.iloc[:0], 10.3, 4.0) is None


def test_tolerance_and_target_parameters():
    e = _e(err=0.08, persist_err=0.15)
    r2 = fv.summarize(e, 0.2, 0.8)
    r05 = fv.summarize(e, 0.05, 0.8)
    assert r2["rows"][0]["within"] > r05["rows"][0]["within"]
    assert set(r2["rows"][0]["within_t"]) == {"0.05", "0.1", "0.2"}
    assert r2["rows"][0]["within_t"]["0.2"] == r2["rows"][0]["within"]
    assert r2["reliable_min"] == 240 and r05["reliable_min"] == 0
    assert fv.summarize(e, 0.1, 0.99)["reliable_min"] <= fv.summarize(e, 0.1, 0.5)["reliable_min"]


def test_snapshot_compare_hourly():
    """Klien 20 Des: snapshot forecast vs PWD aktual per jam, seluruh panjang ramalan (tidak dibatasi horizon 4 jam)."""
    import pandas as pd
    from app.core import fc_validate as fv
    c = pd.Timestamp("2026-12-20 07:00", tz="UTC")
    t = pd.date_range(c, periods=6 * 120 + 1, freq="30s")            # ramalan 6 jam
    series = {"t": [x.isoformat() for x in t], "ecd": [9.6] * len(t)}
    yi = pd.date_range(c - pd.Timedelta(hours=1), c + pd.Timedelta(hours=5), freq="30s")   # PWD sampai jam ke-5
    y = pd.Series(9.5, index=yi)
    y[y.index > c + pd.Timedelta(hours=3)] = 9.8
    r = fv.snapshot_compare(series, c, y, 9.5, tol=0.15)
    assert [h["h"] for h in r["hourly"]] == [1, 2, 3, 4, 5]
    assert r["hourly"][0]["diff"] == 0.1 and r["hourly"][0]["within"] == 1.0
    assert r["hourly"][4]["diff"] == -0.2 and r["hourly"][4]["mae_persist"] == 0.3
    assert r["summary"]["covered_min"] == 300 and len(r["actual"]["t"]) == len(yi)
    assert fv.snapshot_compare(series, c, y, None)["summary"] is None


def test_snapshot_band_and_anomalies():
    """Klien 24 Des: pita P10–P90 di sekitar ramalan snapshot; PWD keluar pita ≥ 3 titik berurutan = periode anomali."""
    from app.core import forecast as fc
    c = pd.Timestamp("2026-12-20 07:00", tz="UTC")
    t = pd.date_range(c, periods=5 * 120 + 1, freq="30s")
    series = {"t": [x.isoformat() for x in t], "ecd": [9.6] * len(t)}
    y = pd.Series(9.6, index=pd.date_range(c - pd.Timedelta(hours=1), c + pd.Timedelta(hours=5), freq="30s"))
    y[(y.index > c + pd.Timedelta(hours=1)) & (y.index <= c + pd.Timedelta(minutes=70))] = 9.3      # 20 titik di bawah P10
    y[(y.index > c + pd.Timedelta(hours=4)) & (y.index <= c + pd.Timedelta(minutes=260))] = 10.2    # 40 titik di atas P90
    y[c + pd.Timedelta(hours=2)] = 10.5                                                              # 1 titik: noise
    r = fv.snapshot_compare(series, c, y, 9.6)
    lo, hi = fc.band_offsets([1.0])
    i = r["forecast"]["t"].index((c + pd.Timedelta(hours=1)).isoformat())
    assert r["forecast"]["p10"][i] == round(9.6 + lo[0], 3) and r["forecast"]["p90"][i] == round(9.6 + hi[0], 3)
    a = r["anomalies"]
    assert [x["side"] for x in a] == ["below", "above"] and [x["n"] for x in a] == [20, 40]
    assert a[1]["max_dev"] == round(10.2 - 9.6 - float(fc.band_offsets([4.0])[1][0]), 2) and a[1]["y_ext"] == 10.2
    assert len(r["outside"]["t"]) == 61 and r["summary"]["in_band"] == round(1 - 61 / 600, 3)
    assert r["band"]["wells"] == 28
