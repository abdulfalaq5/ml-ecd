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


def _drill():
    md = np.arange(3182.5, 4400, 5.0)
    return pd.DataFrame({"md": md, "rop": np.where((md > 4200) & (md < 4280), 25.0, 120.0),
                         "ecd": np.where((md > 3600) & (md < 3700), 12.85, 10.0)})


def test_analyze_alerts_from_drilling_data():
    log = cm.parse_oh_log(_las(), "x.las")
    md = np.arange(3000, 4500, 10.0)
    ppfg = pd.DataFrame({"md": md, "tvd": md * 0.6, "pp": np.where((md > 3600) & (md < 3800), 3.0, 8.6),
                         "sfg": np.where((md > 4000) & (md < 4100), 9.8, 8.0), "fg_min": 13.0, "fg_max": 15.0})
    sv = _survey()
    sv["dls"] = np.where((sv["md"] >= 3800) & (sv["md"] <= 3900), 6.0, 1.0)
    dets = [{"md": 3450 + i * 5, "detector": "packoff", "label": "Pack-off", "level": "ADVISORY", "start": "2026-12-01T00:00:00+00:00"} for i in range(3)]
    dets += [{"md": 3300 + i * 3, "detector": "tag", "label": "Tag", "level": "ADVISORY", "start": "2026-12-01T00:00:00+00:00"} for i in range(5)]
    wiper = [{"md": 4250, "detector": "overpull", "label": "Overpull", "value": 230, "baseline": 200, "start": "2026-12-02T00:00:00+00:00"}]
    r = cm.analyze(shoe=3180, td=4400, bit=8.5, mw=9.0, survey=sv, ppfg=ppfg, drill=_drill(), log=log,
                   detections=dets, wiper=wiper)
    by = {}
    for z in r["zones"]:
        by.setdefault(z["type"], []).append(z)
    assert [z["a"] for z in r["zones"]] == sorted(z["a"] for z in r["zones"])
    assert all(z["rec"] and z["desc"] and z["level"] in ("WARNING", "ADVISORY") for z in r["zones"])   # rekomendasi otomatis
    assert by["washout"][0]["title"] == "Washed-out shale" and 3290 <= by["washout"][0]["a"] <= 3310
    assert any(z["title"] == "Undergauge sands" for z in by["undergauge"])
    assert 3590 <= by["diff"][0]["a"] <= 3620                       # ΔP = 0.052·6·~3600 ft TVD ≈ 1.100 psi > 1000
    assert by["collapse"][0]["a"] >= 3990                           # SFG 9.8 > MW 9.0
    assert by["ecd_fg"][0]["level"] == "WARNING"                    # ECD 12.85 vs FG 13.0 (margin < 0.2)
    assert by["dls"][0]["level"] == "WARNING"
    assert len(by["hole"]) == 1 and by["hole"][0]["a"] < 3460       # 3 pack-off; tag saat bor tidak jadi alert
    assert by["wiper"][0]["level"] == "WARNING"                     # 30 klb ≥ 25
    assert "slow" not in by and "loss" not in by                    # ROP lambat bukan alert
    assert r["tracks"]["log"]["invalid"] and r["tracks"]["drill"]["rop"]
    assert r["schematic"]["callouts"]["td"]["md"] == 4400


def test_break_circulation_avoids_depleted():
    zones = [{"type": "diff", "a": 4100, "b": 4300, "title": "Depleted sands"}]
    s = cm.suggestions(3180, 6000, 9.0, zones, [], cm.DEFAULTS)
    assert all(not (4050 <= p <= 4300) for p in s["break_points"])
    assert "Hindari BC" in s["break_circ"]
    assert "Tidak ada overpull" in s["tight_spot"]


def test_parse_lwd_resistivity_no_caliper():
    """LWD BEKA 00257 (12 Des): GR + P16H/P40H tanpa caliper; resistivity terdalam dipakai, nilai null/≤0 dibuang."""
    head = ["~VERSION", " VERS. 2.0 :", " WRAP. NO :", "~WELL", " NULL . -999.25 :", "~CURVE", "DEPT .ft :Depth",
            "GR .gAPI :Gamma", "P16H .ohm.m :Res 16", "P40H .ohm.m :Res 40", "~ASCII"]
    rows = [f" {1800 + i * 0.5} 90 1.5 {-999.25 if i == 0 else 4.4}" for i in range(400)]
    log = cm.parse_oh_log(("\n".join(head + rows) + "\n").encode(), "lwd.las")
    assert log["cal_curve"] is None and log["res_curve"] == "P40H"
    assert log["res"][0] is None and log["res"][1] == 4.4
    r = cm.analyze(shoe=1850, td=1990, bit=12.25, mw=9.0, survey=_survey(), ppfg=pd.DataFrame(), drill=pd.DataFrame(),
                   log=log, detections=[], wiper=[])
    t = r["tracks"]["log"]
    assert len(t["res"]) == len(t["md"]) and not r["zones"]
    old = {k: v for k, v in log.items() if not k.startswith("res")}          # log yang tersimpan sebelum ada resistivity
    r = cm.analyze(shoe=1850, td=1990, bit=12.25, mw=9.0, survey=_survey(), ppfg=pd.DataFrame(), drill=pd.DataFrame(),
                   log=old, detections=[], wiper=[])
    assert r["tracks"]["log"]["res"] == []
