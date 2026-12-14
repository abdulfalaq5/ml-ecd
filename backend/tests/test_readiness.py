import numpy as np
import pandas as pd

from app.ml.pipeline import misread_ecd
from app.ml.readiness import evaluate

SV = pd.DataFrame({"md": [0.0, 5000.0], "tvd": [0.0, 4800.0], "inc": [0.0, 20.0]})


def frame(n=1000, **kw):
    idx = pd.date_range("2026-12-01", periods=n, freq="30s", tz="UTC")
    d = {"flow_in": 600.0, "spp": 2000.0, "rpm": 60.0, "wob": 10.0, "rop": 50.0, "hookload": 100.0, "torque": 5.0, "bit_depth": 5000.0, "hole_depth": 5000.0,
         "ecd": 10.5, "mw": 10.0, "state": "DRILL_ROT", "inc_bit": 20.0, "hole_size": 8.5, **kw}
    return pd.DataFrame(d, index=idx)


def codes(r):
    return {c["key"]: (c["status"], c["code"]) for c in r["checks"]}


def test_ready_and_partial():
    r = evaluate(frame(), SV)
    assert r["status"] == "ready" and r["n_label"] == 1000
    assert evaluate(frame(hole_size=np.nan), SV)["status"] == "partial"
    assert codes(evaluate(frame(inc_bit=np.nan), SV.iloc[0:0]))["survey"] == ("warn", "no_survey")
    assert codes(evaluate(frame(bit_depth=6000.0, hole_depth=6000.0), SV))["survey"] == ("warn", "survey_short")
    assert codes(evaluate(frame(wob=np.nan), SV))["rec01"] == ("warn", "rig_missing")
    assert evaluate(frame(100), SV)["status"] == "partial"


def test_blocked():
    assert evaluate(pd.DataFrame(), SV)["status"] == "blocked"
    assert codes(evaluate(frame(ecd=np.nan), SV))["rec02"] == ("fail", "no_ecd")
    r = evaluate(frame(mw=np.nan), SV)
    assert r["status"] == "blocked" and codes(r)["mw"] == ("fail", "no_mw")


def test_ecd_below_mw_flagged():
    f = frame()
    f.iloc[:300, f.columns.get_loc("ecd")] = 9.0
    r = evaluate(f, SV)
    assert r["n_label"] == 700 and codes(r)["quality"] == ("warn", "below_mw")


def test_depth_spike_does_not_fake_short_survey():
    f = frame()
    f["hole_reached"] = 5000.0
    f.iloc[:2, f.columns.get_loc("bit_depth")] = 26000.0
    f.iloc[:2, f.columns.get_loc("hole_depth")] = 26000.0
    r = evaluate(f, SV)
    assert r["status"] == "ready" and codes(r)["depth"] == ("ok", "depth_jump")


def test_quality_normal():
    q = evaluate(frame(), SV)["quality"]
    assert q["status"] == "ok" and q["med"] == 0.5 and q["notes"] == []
    assert "quality" not in evaluate(frame(mw=np.nan), SV)


def spike(n, spp):
    f = frame()
    f.iloc[300:300 + n, f.columns.get_loc("ecd")] = 17.0         # 6,5 ppg di 5.000 ft = ±1.690 psi
    f.iloc[300:300 + n, f.columns.get_loc("spp")] = spp
    return f


def test_quality_spike_flagged_without_changing_readiness():
    """SPP ikut naik: bisa nyata, jadi tetap dipakai dan hanya ditandai."""
    r = evaluate(spike(40, 3700.0), SV)
    assert r["status"] == "ready" and r["n_label"] == 1000
    assert r["quality"]["status"] == "check" and r["quality"]["notes"][0]["v"] == {"n": 40, "pct": 4.0, "max": 17.0}
    q = evaluate(spike(5, 3700.0), SV)["quality"]                # sedikit: disebut saja
    assert q["status"] == "ok" and q["notes"][0]["code"] == "ecd_spike"


def test_misread_ecd_noted_and_not_counted_as_spike():
    q = evaluate(spike(195, 2000.0), SV)["quality"]              # MUTI 011: PWD macet, SPP tetap
    assert q["status"] == "ok" and q["p95"] == 0.5
    assert q["notes"] == [{"code": "ecd_misread", "status": "ok", "v": {"n": 195, "pct": 19.5, "max": 17.0}}]


def test_misread_rule_keeps_what_cannot_be_disproved():
    assert misread_ecd(spike(40, 2000.0)).sum() == 40
    assert not misread_ecd(spike(40, 3700.0)).any()              # pack-off: SPP ikut naik
    shallow = spike(40, 2000.0)
    shallow["bit_depth"] = 100.0                                 # 6,5 ppg di 100 ft hanya ±34 psi
    assert not misread_ecd(shallow).any()
    flow = spike(40, 2000.0 * 1.2 ** 1.8)                        # SPP naik karena flow naik, bukan karena annulus
    flow.iloc[300:340, flow.columns.get_loc("flow_in")] = 720.0
    assert misread_ecd(flow).sum() == 40
    high = frame(ecd=12.0)                                       # selisih tinggi terus-menerus (MW salah / lateral panjang)
    assert not misread_ecd(high).any()
    assert misread_ecd(frame().iloc[0:0]).empty


def test_quality_high_interval_merged():
    f = frame()
    f["bit_depth"] = np.linspace(1000, 4999, len(f))
    f.loc[f.bit_depth.between(2400, 3199.9), "ecd"] = 11.8
    r = evaluate(f, SV)
    assert r["status"] == "ready" and r["quality"]["status"] == "check"
    assert [c["v"] for c in r["quality"]["notes"]] == [{"from": 2400, "to": 3200, "d": 1.8}]
