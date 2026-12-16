"""Bukti kuantitatif per deteksi: aktual vs harapan, selisih, konteks, pengulangan di kedalaman."""
import numpy as np

from app.anomaly import detectors as D
from app.anomaly import evidence as E
from tests.test_packoff_potential import _frame


def test_packoff_facts_actual_vs_expected():
    d = _frame(800.0)
    rng = np.random.default_rng(0)
    d["spp"] = d["spp"] + rng.normal(0, 15, len(d))      # derau supaya MAD konteks > 0
    po = [x for x in D.run(d)["detections"] if x["detector"] == "packoff"]
    assert po
    f = next(x for x in po[0]["facts"] if x["k"] == "spp")
    assert f["ref"] == "same_flow" and abs(f["exp"] - 2200) < 60 and f["d"] > 600 and f["dp"] > 25
    assert f["pct"] >= 99 and f["z"] > 10                  # jauh di atas 6 jam (data) sebelumnya
    assert "SPP" in po[0]["summary"] and "harapan pada flow sama" in po[0]["summary"]
    assert po[0]["po_alpha"] == D.DEFAULTS["po_transmission"]


def test_no_meaningless_percent_or_zero_facts():
    f = E._fact("wob", 3.3, "klb", 0.7, "baseline", 1)
    assert "dp" not in f and f["d"] == 2.6               # baseline < 2 klb: tanpa persentase
    assert E._fact("spp", 2400, "psi", 2000, "baseline", 0)["dp"] == 20


def test_repeats_same_depth():
    mk = lambda h, md: {"detector": "overpull", "start": f"2026-11-18T{h:02d}:00:00+00:00", "md": md}
    dets = [mk(1, 5300.0), mk(5, 5350.0), mk(9, 6000.0), mk(12, 5320.0)]
    r = E.repeats(dets, dets[-1])
    assert r == {"n_24h": 3, "n_depth": 2, "depth_ft": 100.0}


def test_absolute_thresholds_packoff_psi_and_torque_kftlb():
    """Klien 17 Des: pack-off ≥ 350 psi di atas SPP normal, torque spike ≥ 3 kft·lb di atas torque normal."""
    n = lambda d, p=None: sum(x["detector"] == "packoff" for x in D.run(d, p)["detections"])
    assert n(_frame(300.0)) == 0                                   # +13,6 % tetapi hanya 300 psi
    assert n(_frame(400.0)) == 1
    assert n(_frame(300.0), {"spp_rise_psi": 0}) == 1              # 0 = hanya ambang persen
    rng = np.random.default_rng(1)

    def tq(jump):
        d = _frame(0.0)
        d["torque"] = 5.0 + rng.normal(0, 0.2, len(d))
        d.loc[d.index[200:210], "torque"] = 5.0 + jump
        return sum(x["detector"] == "torque" for x in D.run(d)["detections"])
    assert tq(2.0) == 0 and tq(3.5) == 1                           # 2 kft·lb > 4×MAD, tetapi < 3 kft·lb
    assert "350 psi" in next(c["rule"] for c in D.criteria() if c["detector"] == "packoff")
