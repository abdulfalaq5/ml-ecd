"""Casing Alert Map: zona bahaya dari PPFG, caliper/GR, IROP; parser OH log; usulan break circulation."""
import numpy as np
import pandas as pd

from app.core import casing_map as cm


def _las(depth_unit="F"):
    rows = []
    for i in range(int((4400 - 3100) / 0.5)):
        d = 3100 + i * 0.5
        gr = 60 if 3900 < d < 4150 else 115
        cal = 10.2 if 3300 < d < 3500 else (8.25 if 3950 < d < 4100 else (5.5 if 4300 < d < 4320 else 8.6))
        dd = d / 3.28084 if depth_unit == "M" else d
        rows.append(f" {dd:.3f} {gr:.1f} {cal:.3f}")
    head = ["~VERSION", " VERS. 2.0 :", " WRAP. NO :", "~WELL", " NULL . -999.25 :", "~CURVE",
            f"DEPT .{depth_unit} :Depth", "GR .GAPI :Gamma", "CALI .IN :Caliper", "~A"]
    return ("\n".join(head + rows) + "\n").encode()


def _survey():
    md = np.arange(0, 4500, 100.0)
    inc = np.clip((md - 1200) / 2400 * 15, 0, 15)
    return pd.DataFrame({"md": md, "inc": inc, "azi": 45.0})


def test_parse_oh_log_ft_and_m():
    a = cm.parse_oh_log(_las("F"), "x.las")
    b = cm.parse_oh_log(_las("M"), "x.las")
    assert a["gr_curve"] == "GR" and a["cal_curve"] == "CALI"
    assert abs(a["md_min"] - 3100) < 1 and abs(b["md_max"] - a["md_max"]) < 1


def test_analyze_zones_from_log_ppfg_rop():
    log = cm.parse_oh_log(_las(), "x.las")
    md = np.arange(3000, 4500, 10.0)
    ppfg = pd.DataFrame({"md": md, "tvd": md * 0.6, "pp": np.where((md > 3600) & (md < 3800), 3.0, 8.6),
                         "sfg": 8.0, "fg_min": 13.0, "fg_max": 15.0})
    rmd = np.arange(3182.5, 4400, 5.0)
    rop = pd.DataFrame({"md": rmd, "rop": np.where((rmd > 4200) & (rmd < 4280), 25.0, 120.0)})
    r = cm.analyze(shoe=3180, td=4400, bit=8.5, mw=9.0, survey=_survey(), ppfg=ppfg, rop=rop, log=log,
                   detections=[], wiper=[])
    types = {z["type"]: z for z in r["zones"] + r["other_zones"]}
    assert len(r["zones"]) <= cm.MAX_ZONES
    assert [z["a"] for z in r["zones"]] == sorted(z["a"] for z in r["zones"])
    assert types["washout"]["title"] == "Washed-out shale" and 3290 <= types["washout"]["a"] <= 3310
    assert types["undergauge"]["title"] == "Undergauge sands"
    assert "diff" in types and 3590 <= types["diff"]["a"] <= 3620   # ΔP = 0.052·6·~3600 ft TVD ≈ 1.100 psi > 1000
    assert "slow" in types
    assert "collapse" not in types and "loss" not in types
    assert r["tracks"]["log"]["invalid"]                              # caliper 5.5 in = pad tertutup
    assert r["schematic"]["callouts"]["td"]["md"] == 4400


def test_break_circulation_avoids_depleted():
    zones = [{"type": "diff", "a": 4100, "b": 4300, "title": "Depleted sands"}]
    s = cm.suggestions(3180, 6000, 9.0, zones, [], cm.DEFAULTS)
    assert all(not (4050 <= p <= 4300) for p in s["break_points"])
    assert "Hindari BC" in s["break_circ"]
    assert "Tidak ada overpull" in s["tight_spot"]
