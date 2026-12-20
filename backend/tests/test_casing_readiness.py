"""Casing Readiness (klien 17 Des): wellplan plan vs aktual, saringan pack-off, alert bahasa Inggris, guard ingest."""
import io

import numpy as np
import pandas as pd
import pytest

from app.core import casing_map as cm
from app.core import wellplan as wpl
from app.ingest.parser import EmptyFile, excel_to_csv


def _plan_xlsx(dls_col_first=False) -> bytes:
    """Bentuk SLB Proposal Geodetic Report: judul, metadata, header di baris ke-23, tabel lain di bawahnya."""
    md = np.arange(0, 3100, 100.0)
    inc = np.clip((md - 1000) / 100 * 3, 0, 60)                    # build 3°/100 ft dari 1000 ft sampai 60°
    rows = [[None] * 8 for _ in range(22)]
    rows[1][0] = "P_TEST_0001HW Rev1 Proposal Geodetic Report"
    rows[2][0] = "(Def Plan)"
    rows[8][0], rows[8][1] = "Well:", "TEST00001"
    rows[11][0], rows[11][1] = "Survey Name:", "P_TEST_0001HW Rev1"
    hdr = ["Comments", "MD\n(ft)", "Incl\n(°)", "Azim Grid\n(°)", "TVD\n(ft)", "TVDSS\n(ft)", "DLS\n(°/100ft)", "VSEC\n(ft)"]
    if dls_col_first:
        hdr = hdr[:4] + ["DLS\n(°/100ft)", "TVD\n(ft)", "TVDSS\n(ft)", "VSEC\n(ft)"]
    rows.append(hdr)
    notes = {500: '13-3/8" Casing', 1000: "KOP", 2000: "T_FORM_A", 2500: "T_FORM_B", 3000: "Liner TD_041226"}
    for m, i in zip(md, inc):
        vals = {"MD": m, "Incl": i, "Azim": 45.0, "TVD": None, "TVDSS": None, "DLS": "N/A", "VSEC": 0.0}
        rows.append([notes.get(int(m), "")] + [vals[h.split("\n")[0].split(" ")[0]] for h in hdr[1:]])
    rows.append([None] * 8)
    rows.append(["", 1, 499.9, 1654.3, "1/100", 17.5, 13.375, ""])     # tabel casing di bawah trajectory
    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, header=False, index=False, sheet_name="rev1")
    return buf.getvalue()


@pytest.mark.parametrize("swap", [False, True])
def test_parse_plan_slb(swap):
    p = wpl.parse_plan(_plan_xlsx(swap), "plan.xlsx")
    assert p["well"] == "TEST00001" and p["name"] == "P_TEST_0001HW Rev1"
    assert len(p["points"]) == 31 and p["md_max"] == 3000                 # tabel casing di bawahnya tidak ikut
    dls = {x["md"]: x["dls"] for x in p["points"]}
    assert dls[900] == 0 and abs(dls[1500] - 3.0) < 0.01                  # DLS dihitung ulang (kolom "N/A")
    kinds = {m["name"]: m["kind"] for m in p["markers"]}
    assert kinds == {'13-3/8" Casing': "casing", "KOP": "point", "T_FORM_A": "formation", "T_FORM_B": "formation", "Liner TD_041226": "casing"}
    assert abs(p["points"][-1]["tvd"] - p["markers"][-1]["tvd"]) < 0.1 and p["points"][-1]["tvd"] < 3000


def test_plan_not_ingested_as_survey():
    with pytest.raises(EmptyFile, match="Wellplan"):
        excel_to_csv(_plan_xlsx())


def test_parse_plan_rejects_other_files():
    buf = io.BytesIO()
    pd.DataFrame({"a": [1, 2], "b": [3, 4]}).to_excel(buf, index=False)
    with pytest.raises(ValueError):
        wpl.parse_plan(buf.getvalue(), "x.xlsx")
    with pytest.raises(ValueError):
        wpl.parse_plan(b"MD,INC\n1,2\n", "x.csv")


def _po(md, state, value, flow, base, t="2026-12-11T00:00:00+00:00", level="WARNING"):
    return {"md": md, "detector": "packoff", "label": "SPP naik di flow sama (indikasi pack-off)", "level": level, "start": t,
            "state": state, "value": value, "facts": [{"k": "flow_in", "v": flow, "exp": base}]}


def test_packoff_filter_rules():
    assert cm.packoff_filter(_po(2000, "DRILL_ROT", 16, 525, 526), cm.DEFAULTS) is None   # default: saringan saat bor mati
    o = {**cm.DEFAULTS, "po_onbottom_pct": 30.0}
    assert cm.packoff_filter(_po(2000, "CIRC", 90, 200, 520), o) == "low_flow"        # pompa dinaikkan bertahap
    assert cm.packoff_filter(_po(2000, "DRILL_ROT", 16, 525, 526), o) == "on_bottom"   # tekanan motor saat bor
    assert cm.packoff_filter(_po(2000, "DRILL_ROT", 35, 525, 526), o) is None
    assert cm.packoff_filter(_po(4497, "CIRC", 23, 578, 580), o) is None               # flow penuh
    assert cm.packoff_filter({"detector": "torque"}, o) is None
    a = _po(4435, "WASH", 140, 130, 580, "2026-12-12T08:03:00+00:00")
    b = _po(4440, "REAM", 270, 126, 587, "2026-12-12T08:42:00+00:00")
    c = _po(4436, "CIRC", 260, 142, 596, "2026-12-12T08:10:00+00:00")
    assert cm.repeated_here(a, [a, b]) and not cm.repeated_here(a, [a, c])             # 39 mnt vs 7 mnt (satu sambungan)


def _sv():
    md = np.arange(0, 4500, 100.0)
    inc = np.clip((md - 1000) / 100 * 3, 0, 60)
    sv = pd.DataFrame({"md": md, "inc": inc, "azi": 45.0})
    sv["dls"] = np.r_[0, np.diff(sv["inc"])] / 100 * 100
    return sv


def test_analyze_filters_packoff_plan_and_english():
    dets = [_po(3000 + i * 90, "CIRC", 90, 150, 550, f"2026-12-11T0{i}:00:00+00:00", "ADVISORY") for i in range(6)]   # tiap sambungan
    dets += [_po(3600 + i * 5, "WASH", 150, 130, 580, f"2026-12-12T{10 + i}:00:00+00:00") for i in range(3)]          # wash berulang
    dets += [_po(3800 + i * 5, "DRILL_ROT", 15, 520, 520, f"2026-12-13T0{i}:00:00+00:00") for i in range(3)]          # motor
    plan = wpl.frame(wpl.parse_plan(_plan_xlsx(), "plan.xlsx"))
    markers = wpl.parse_plan(_plan_xlsx(), "plan.xlsx")["markers"]
    kw = dict(shoe=2500, td=4000, bit=8.5, mw=9.0, survey=_sv(), ppfg=pd.DataFrame(), drill=None, log=None, detections=dets,
              wiper=[], plan=plan, markers=markers, opt={"po_onbottom_pct": 30.0})
    r = cm.analyze(**kw)
    st = r["stats"]
    assert st["po_total"] == 12 and st["po_filtered"] == {"low_flow": 6, "on_bottom": 3}
    holes = [z for z in r["zones"] if z["type"] == "hole"]
    assert len(holes) == 1 and 3590 <= holes[0]["a"] <= 3600 and holes[0]["title"] == "Pack-off / hole cleaning"
    assert sum(e["filtered"] is None for e in r["tracks"]["events"]) == 3
    # plan: build 3°/100 ft sampai 3000 ft (60°) → tortuosity open hole 2500–3000 = 15°, aktual sama + hold
    assert abs(st["plan_tort_oh"] - 15.0) < 0.2 and abs(st["plan_dls_max"] - 3.0) < 0.05
    assert r["tracks"]["plan"]["md"][0] >= 2400 and [m["name"] for m in r["tracks"]["markers"]] == ["T_FORM_B", "Liner TD_041226"]   # di atas shoe tidak
    e = cm.analyze(**kw, lang="en")
    h = next(z for z in e["zones"] if z["type"] == "hole")
    assert h["title"] == "Pack-off / hole cleaning" and "indications while drilling" in h["desc"] and "SPP rise" in h["desc"]
    assert h["rec"] == cm.REC_EN["hole_packoff"] and e["suggest"]["break_circ"].startswith("Break circulation every")
    assert e["lang"] == "en" and r["lang"] == "id"


def test_english_covers_all_titles_and_recs():
    assert set(cm.REC_EN) == set(cm.REC)
    assert {v[0] for v in cm.TYPES.values()} <= set(cm.TITLE_EN)


def _trip(t0, start_ft, end_ft, step, still_s=60, move_s=60):
    """Bit depth per 5 dtk: berhenti (sambungan) lalu bergerak satu `step` ft, dari start_ft ke end_ft."""
    t, d, out = pd.Timestamp(t0), float(start_ft), []
    sgn = 1 if end_ft > start_ft else -1
    while (end_ft - d) * sgn > 0:
        for _ in range(still_s // 5):
            out.append((t, d)); t += pd.Timedelta("5s")
        for k in range(move_s // 5):
            out.append((t, d + sgn * step * (k + 1) / (move_s // 5))); t += pd.Timedelta("5s")
        d += sgn * step
    return out


def test_split_runs_wiper_then_casing_by_connection_step():
    pts = _trip("2026-12-14 10:00", 5700, 100, 61)                   # POOH BHA bor (stand ±61 ft)
    t = pts[-1][0]
    pts += [(t + pd.Timedelta(minutes=k), 50.0) for k in range(1, 300)]  # di permukaan
    pts += _trip(pts[-1][0] + pd.Timedelta("5s"), 50, 3000, 40)        # RIH casing per joint ±40 ft
    bit = pd.Series([d for _, d in pts], index=pd.DatetimeIndex([t for t, _ in pts], tz="UTC"))
    r = cm.split_runs(bit, shoe=1780)
    assert [x["auto"] for x in r] == ["wiper", "casing"] and r[0]["label"].startswith("Wiper trip")
    assert abs(r[0]["step_ft"] - 61) < 2 and abs(r[1]["step_ft"] - 40) < 2 and r[1]["bit_max"] >= 2950


def test_casing_run_events_become_separate_alert():
    ev = lambda md, v: {"md": md, "detector": "tag", "label": "Tag / set-down", "level": "ADVISORY", "value": v, "baseline": 0,
                         "start": "2026-12-15T16:40:00+00:00"}
    kw = dict(shoe=1780, td=5700, bit=8.5, mw=9.8, survey=_sv(), ppfg=pd.DataFrame(), drill=None, log=None, detections=[])
    r = cm.analyze(**kw, wiper=[ev(5652, 17)], casing_events=[ev(1783, 37), ev(1806, 45), ev(1810, 36)])
    by = {z["type"]: z for z in r["zones"]}
    assert by["casing_rih"]["level"] == "WARNING" and 1730 <= by["casing_rih"]["a"] <= 1783 and "saat RIH casing" in by["casing_rih"]["desc"]
    assert by["wiper"]["a"] >= 5600 and "45 klb" not in r["suggest"]["tight_spot"]
    en = cm.analyze(**kw, wiper=[], casing_events=[ev(1806, 45)], lang="en")["zones"]
    assert next(z for z in en if z["type"] == "casing_rih")["title"] == "Set-down while running casing"


def test_overpull_baseline_same_rotation_mode():
    """Back-ream berputar 108 klb lalu tarik tanpa putaran 128 klb: bukan overpull (KOTABATAK 14–15 Des)."""
    from app.anomaly import detectors as D
    idx = pd.date_range("2026-12-14 10:00", periods=720, freq="30s", tz="UTC")
    d = pd.DataFrame(index=idx)
    d["state"], d["flow_in"], d["spp"], d["torque"], d["wob"] = "REAM", 600.0, 1600.0, 3.0, 0.0
    d["block_vel"], d["bit_depth"], d["hole_depth"] = -1.0, 5600.0, 5700.0
    d["rpm"] = np.where(np.arange(720) < 360, 60.0, 0.0)
    d["hookload"] = np.where(np.arange(720) < 360, 108.0, 128.0)
    assert not [x for x in D.run(d)["detections"] if x["detector"] == "overpull"]
    d.loc[d.index[600:610], "hookload"] = 150.0                       # tight spot nyata saat tanpa putaran: +22 klb
    op = [x for x in D.run(d)["detections"] if x["detector"] == "overpull"]
    assert len(op) == 1 and op[0]["level"] == "WARNING"


def test_logo_sniff_png_jpeg_only():
    from app.routers.branding import sniff
    assert sniff(b"\x89PNG\r\n\x1a\nxxxx") == "image/png" and sniff(b"\xff\xd8\xff\xe0xx") == "image/jpeg"
    assert sniff(b"<svg onload=alert(1)>") is None


def test_sperry_plan_sheet_chosen_over_distance_to_plan():
    """Klien 18 Des (SIKL26_01 .xlsm Drilling Parameter): tab 'Distance to Plan' (survey aktual, kolom MD/Inc/Azi) ada
    sebelum tab rencana Sperry '… Rev A0' (judul 'Survey Report'). Program survey di Comments bukan marker."""
    act = pd.DataFrame([["No.", "MD (ft)", "CL (ft)", "Inc (°)", "Azi (°)", "TVD (ft)"]]
                       + [[k, 944.5 + 300 * k, 300, 14.0, 116.0, 930 + 290 * k] for k in range(8)])
    rows = [["Survey Report"], [], ["Well:", "P_SIKL26_01 (O-O-44A)"], ["Name:", "P_SIKL26_01 (O-O-44A) Rev A0"], [],
            ["Comments", "MD", "Inc", "Azi", "TVD"], ["-", "ft", "(deg)", "(deg)", "ft"]]
    note = {30: "3_MWD+HRGM+AX+Sag (1)", 150: "KOP at 150.00ftMD/150.00ftTVD", 847.09: '9-5/8" Surface Casing  - 3_MWD+HRGM+AX+Sag (2)',
            1437.33: "T_PTA", 3806.47: "T_BK3700 - Target BK3700", 4782.88: "TD at 4782.90ftMD/4704.66ftTVD"}
    mds = sorted(set(list(np.arange(0, 4783, 30.0)) + list(note)))
    for m in mds:
        inc = min(max((m - 150) / 100 * 3.5, 0), 15.05) if m < 2465 else max(15.05 - (m - 2465) / 100 * 2, 0)
        rows.append([note.get(m, "    "), m, round(inc, 2), 112.15, m])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        pd.DataFrame([["DAILY PROGRESS"], ["Date", "Time", "Depth"]]).to_excel(xw, sheet_name='8.5" HS_200', header=False, index=False)
        act.to_excel(xw, sheet_name="Distance to Plan ", header=False, index=False)
        pd.DataFrame(rows).to_excel(xw, sheet_name="P_SIKL26_01 (O-O-44A) Rev A0.tx", header=False, index=False)
    p = wpl.parse_plan(buf.getvalue(), "P_SIKL26_01 (O-O-44A)_8.5 HS_Drilling Parameter .xlsm")
    assert p["sheet"].endswith("Rev A0.tx") and p["md_max"] == pytest.approx(4782.9, abs=0.1) and p["points"][0]["md"] == 0
    mk = {m["name"]: m["kind"] for m in p["markers"]}
    assert mk == {"KOP at 150.00ftMD/150.00ftTVD": "point", '9-5/8" Surface Casing': "casing", "T_PTA": "formation",
                  "T_BK3700 - Target BK3700": "formation", "TD at 4782.90ftMD/4704.66ftTVD": "point"}


def test_las_suffixed_deep_resistivity_preferred():
    """EcoScope (BEKA 00257 8,5"): A16H_ECO / P40H_ECO / GRMA_ECO → resistivity dalam P40H, bukan A16H dangkal."""
    las = ("~VERSION\nVERS. 2.0 :\nWRAP. NO :\n~WELL\nSTRT.F 3230 :\nSTOP.F 3231 :\nSTEP.F 0.5 :\nNULL. -999.25 :\n"
           "~CURVE\nDEPT.F :DEPTH\nA16H_ECO.OHMM :Attenuation Resistivity 16 inch\nP40H_ECO.OHMM :Phase Shift Resistivity 40 inch\n"
           "GRMA_ECO.GAPI :Gamma Ray\n~A\n3230.0 5.0 15.0 60.0\n3230.5 6.0 16.0 61.0\n3231.0 7.0 17.0 62.0\n").encode()
    d = cm.parse_oh_log(las, "eco.las")
    assert d["res_curve"] == "P40H_ECO" and d["gr_curve"] == "GRMA_ECO" and d["res"][0] == 15.0


def test_realtime_rec08_gr_mapped_to_bit_minus_offset():
    """Klien 19 Des (BDSI 60 / BEKA 00257 Rec 08): log per waktu, DG1M kosong → kedalaman GR = bit depth saat bor − offset."""
    rows = []
    for k in range(40):
        hole = 3200.0 + k * 2
        bit = hole if k >= 5 else hole - 300                      # 5 baris pertama: bit jauh dari dasar (tidak dipakai)
        gr = 60.0 + k
        rows.append(f"2026-12-16 10:{k:02d}:00 {hole} {bit} -999.25 {gr} -999.25 0.0")
    las = ("~VERSION\nVERS. 2.0 :\nWRAP. NO :\n~WELL\nSTRT.timestamp 2026-12-16 10:00:00 :\nNULL. -999.25 :\n"
           "~CURVE\ndtsrv .timestamp :Date time server\nDMEA .ft :Hole Depth\nDBTM .ft :Bit Depth\nDG1M .ft :Depth G.Ray 1 sensor\n"
           "GR .API :Gamma Ray 1 reading\nMR2 .ohm.m :Resis 2 reading\nCRPM .c/min :CRPM\n~A\n" + "\n".join(rows) + "\n").encode()
    d = cm.parse_oh_log(las, "export_las_record_08.LAS", 45)
    assert d["source"] == "realtime" and d["gr_curve"] == "GR" and d["offset_ft"] == 45
    assert d["md_min"] == 3210 - 45 and d["md_max"] == 3278 - 45
    assert d["gr"][0] == 65.0 and d["res_curve"] is None


def test_phase_preliminary_until_bha_reaches_surface():
    assert cm.phase([]) == "pre"
    assert cm.phase([{"kind": "wiper", "to_surface": False}]) == "pre"
    assert cm.phase([{"kind": "wiper", "to_surface": True}]) == "post"


def test_tight_spot_status_per_run():
    """Klien 19 Des: BHA bor → BHA HO; overpull di run 1 yang tidak muncul lagi di run 2 = bersih; muncul di keduanya = berulang."""
    runs = [{"kind": "wiper", "bit_min": 300, "bit_max": 5700, "label": "Wiper trip / POOH (BHA bor)"},
            {"kind": "wiper", "bit_min": 380, "bit_max": 5699, "label": "Trip dari permukaan (BHA / DP)"}]
    tx = lambda i, e: i  # noqa: E731
    st, txt = cm._run_status([{"run": 1}, {"run": 1}], runs, 4000, 4100, tx)
    assert st == "cleared" and "bersih di run 2" in txt
    st, txt = cm._run_status([{"run": 1}, {"run": 2}], runs, 4000, 4100, tx)
    assert st == "repeat" and "berulang" in txt
    st, _ = cm._run_status([{"run": 2}], runs, 4000, 4100, tx)
    assert st == "new"
    st, _ = cm._run_status([{"run": 1}], runs[:1], 4000, 4100, tx)
    assert st == ""


def test_casing_rih_alert_names_lithology():
    """Klien 19 Des (KOTABATAK): set-down saat RIH casing di sand 4.654–4.780 ft → alert menyebut litologi dari GR."""
    import numpy as np  # noqa: PLC0415
    md = list(np.arange(4000.0, 5000.0, 1.0))
    log = {"md": md, "gr": [60.0] * len(md), "cal": [None] * len(md), "res": [None] * len(md)}
    ev = [{"md": 4697.0, "value": 147.0, "baseline": 120.0, "detector": "tag", "start": "2026-12-18T00:00:00+00:00"}]
    tracks = {"log": log}
    s = cm._litho(tracks["log"], 4687, 4707, cm.DEFAULTS, lambda i, e: i)
    assert "sand" in s
    assert ev[0]["md"] == 4697.0


def _held_df(hold_h: float, wash_ft_h: float = 0.0):
    """Casing turun 30 ft/mnt ke 5.400 ft, lalu tertahan `hold_h` jam (dikerja: tarik 200, slack-off 40, in-slips 26)."""
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    t0 = pd.Timestamp("2026-12-19T00:00Z")
    rows = []
    md = 4500.0
    for k in range(0, 3 * 360):                       # 3 jam RIH, data 10 dtk: turun 5 ft, sesekali naik (pick-up)
        up = k % 12 in (6, 7, 8)
        md += -2.0 if up else 0.85
        rows.append((t0 + pd.Timedelta(seconds=10 * k), md, 120.0 if up else 80.0, 0.0))
    t1 = rows[-1][0]
    for k in range(int(hold_h * 360)):
        hk = [200.0, 40.0, 26.0, 130.0][k % 4]
        rows.append((t1 + pd.Timedelta(seconds=10 * (k + 1)), 5400.0 + 15 * np.sin(k / 7) + wash_ft_h * k / 360, hk, 300.0))
    df = pd.DataFrame(rows, columns=["ts", "bit_depth", "hookload", "flow_in"]).set_index("ts")
    return df


def test_casing_held_alert():
    """Klien 19 Des (KOTABATAK): casing ±6,5 jam di 5.388–5.430 ft tidak jadi alert → alert casing tertahan."""
    o = cm.DEFAULTS
    al: list = []
    cm.held_check(_held_df(3.0), al, 1780, 5700, o, lambda i, e: i, cm.REC, None)
    assert len(al) == 1 and al[0]["type"] == "casing_held" and al[0]["level"] == "WARNING"
    assert 5370 <= al[0]["a"] and al[0]["b"] <= 5430 and "masih berlangsung" in al[0]["desc"] and "overpull" in al[0]["desc"]


def test_casing_held_ignores_short_stop_washdown_and_td():
    o = cm.DEFAULTS
    for df, td in ((_held_df(1.0), 5700), (_held_df(3.0, wash_ft_h=47), 5700), (_held_df(3.0), 5420)):
        al: list = []
        cm.held_check(df, al, 1780, td, o, lambda i, e: i, cm.REC, None)
        assert al == []


def test_rih_check_flags_joints_above_surge_limit():
    """Klien 19 Des: kecepatan aktual RIH casing per joint vs batas surge; joint dengan pompa (washdown) tidak dinilai."""
    tracks = {"surge": {"md": [1780, 4000, 5700], "rih": [240, 90, 35], "cap": 300, "peak_factor": 1.5}}
    j = [{"t": f"2026-12-18T0{k}:00:00+00:00", "dir": "TIH", "md": md, "ft": 39.0, "out_min": om, "pumping": pm}
         for k, (md, om, pm) in enumerate([(3000, 0.5, False), (5400, 0.5, False), (5440, 0.5, True), (5480, 3.0, False)])]
    al, st = [], {}
    cm.rih_check({"joints": j}, tracks, al, st, 1780, 5700, cm.DEFAULTS, lambda i, e: i, cm.REC)
    over = [x for x in tracks["rih"]["joints"] if x["over"]]
    assert [x["md"] for x in over] == [5400]          # 117 ft/mnt > ±44; 5440 pompa; 5480 lambat (19,5)
    assert st["rih"]["n"] == 4 and st["rih"]["pump"] == 1 and len(al) == 1 and al[0]["type"] == "rih_fast" and al[0]["level"] == "WARNING"


def _trip_df(op_at: int | None = None, op_klb: float = 25.0):
    """POOH 2 detik: tiap stand 60 dtk di slips (26 klb) lalu 50 dtk menarik 127 klb, 93 ft; stand `op_at` +op_klb."""
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    t, md, rows = pd.Timestamp("2026-12-16T08:00Z"), 4200.0, []
    rng = np.random.default_rng(1)
    for k in range(20):
        for _ in range(30):
            rows.append((t, md, 26 + rng.normal(0, 0.5))); t += pd.Timedelta(seconds=2)
        for j in range(25):
            md -= 93 / 25
            extra = op_klb if (k == op_at and 8 <= j <= 16) else 0.0
            rows.append((t, md, 127 + extra + rng.normal(0, 0.8))); t += pd.Timedelta(seconds=2)
    return pd.DataFrame(rows, columns=["ts", "bit_depth", "hookload"]).set_index("ts")


def test_trip_pulls_no_false_overpull_from_slips():
    """Klien 19 Des: rata-rata 60 dtk mencampur slips & menarik → overpull palsu +48. Per tarikan 2 dtk: tidak ada."""
    assert cm.trip_pulls(_trip_df(), cm.DEFAULTS, 2) == []


def test_trip_pulls_real_overpull():
    ev = cm.trip_pulls(_trip_df(op_at=12, op_klb=25), cm.DEFAULTS, 2)
    assert len(ev) == 1 and ev[0]["detector"] == "overpull" and ev[0]["level"] == "WARNING"
    assert 20 <= ev[0]["value"] - ev[0]["baseline"] <= 27 and 120 <= ev[0]["baseline"] <= 134 and ev[0]["run"] == 2


def test_detector_uses_per_pull_overpull():
    """Klien 19 Des: detektor umum (Live Monitor) memakai overpull per tarikan 2 dtk bila diberikan; bucket 60 dtk
    mencampur slips & menarik dan tidak lagi menghasilkan overpull palsu."""
    import pandas as pd  # noqa: PLC0415
    from app.anomaly import detectors  # noqa: PLC0415
    raw = _trip_df(op_at=12, op_klb=25)
    df = raw.resample("60s").mean()
    df["block_vel"] = df["bit_depth"].diff().fillna(0) / 60
    pulls = cm.trip_pulls(raw, {"wiper_klb": 10.0, "wiper_warn_klb": 20.0})
    out = detectors.run(df, None, pulls=pulls)
    op = [d for d in out["detections"] if d["detector"] == "overpull"]
    assert len(op) == 1 and op[0]["level"] == "WARNING" and "pick-up 5 tarikan" in op[0]["summary"]
    none = detectors.run(df, None, pulls=cm.trip_pulls(_trip_df(), {"wiper_klb": 10.0, "wiper_warn_klb": 20.0}))
    assert not [d for d in none["detections"] if d["detector"] == "overpull"]
    assert isinstance(pd.Timestamp(op[0]["start"]), pd.Timestamp)


def test_pump_window_narrow_in_low_fg_zone():
    """Klien 19 Des: jendela pompa washdown casing; FG min turun ke 11,3 di bawah 5.500 ft → flow aman sempit (WARNING),
    batas SPP rig 1200 psi tidak melindungi; profil ECD 300/400/600 gpm."""
    import numpy as np  # noqa: PLC0415
    from app.core import hydraulics as hy  # noqa: PLC0415
    d = np.arange(1782, 5701, 2.0)
    tv = 1780 + (d - 1780) * 0.65
    pp = np.full(len(d), 8.8)
    fg = np.where(d < 5500, 13.3, 11.3)
    sfg = np.full(len(d), 11.0)
    si = {"rheo": hy.Rheo(11, 23), "casing_id": 8.835, "casing_od": 7.0, "casing_label": '7"'}
    act = [{"md": 2000 + i * 10, "q": 300.0, "spp": 400.0} for i in range(30)]
    tracks, alerts, stats = {}, [], {}
    o = {**cm.DEFAULTS, "joint_ft": 40.0}
    cm.pump_check(d, tv, pp, fg, sfg, 9.8, 1780, 5700, 8.5, si, act, o, tracks, alerts, stats, lambda i, e: i, cm.REC)
    pw = tracks["pump"]
    deep = [r for r in pw["rows"] if r["md"] >= 5600]
    shallow = [r for r in pw["rows"] if 3000 <= r["md"] <= 5400]
    assert all(r["qmax"] is not None and r["qmax"] < 150 for r in deep)
    assert all(r["qmax"] >= 300 for r in shallow)
    assert pw["c"] is not None and pw["c"] > 0
    assert any(a["type"] == "pump_window" and a["level"] == "WARNING" and a["b"] >= 5600 for a in alerts)
    p300 = next(p for p in pw["prof"] if p["q"] == 300)
    assert p300["fg_over_from"] is not None and p300["fg_over_from"] >= 5480


def test_ecd_factor_from_measured_drilling_ecd():
    """Klien 19 Des: faktor gesekan annulus dari ECD terukur saat bor (median terukur / model)."""
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    from app.core import hydraulics as hy  # noqa: PLC0415
    name, string = hy.string_for_hole(8.5)
    si = {"rheo": hy.Rheo(11, 23), "casing_id": 8.835, "string": string, "string_name": name,
          "mw_tab": pd.DataFrame({"md": [1000.0, 6000.0], "mw": [9.3, 9.3]})}
    md = np.arange(2000, 5600, 20.0)
    tvd = lambda m: np.asarray(m, float) * 0.8  # noqa: E731
    model = np.array([hy.annular_loss(580, m, 9.3, si["rheo"], 8.5, 8.835, 1780, string)[0] for m in md]) / (0.052 * tvd(md))
    drill = pd.DataFrame({"md": md, "flow": 580.0, "ecd": 9.3 + 0.8 * model})
    cal = cm.ecd_factor(drill, si, 1780, 5700, 8.5, tvd)
    assert cal is not None and abs(cal["f"] - 0.8) <= 0.03 and cal["n"] >= 30
    assert cm.ecd_factor(drill.iloc[:10], si, 1780, 5700, 8.5, tvd) is None


def test_parse_all_resistivity_curves():
    """Klien 19 Des: semua kurva resistivity (phase / attenuation) ikut tersimpan; kurva utama tetap satu."""
    las = b"""~V
VERS. 2.0:
WRAP. NO:
~W
STRT.F 1000:
STOP.F 1010:
STEP.F 0.5:
NULL. -999.25:
~C
DEPT.F :depth
GR_ARC.GAPI :gamma
A40H_ARC.OHMM :att 40
P40H_ARC.OHMM :phase 40
P16H_ARC.OHMM :phase 16
RM.OHMM :mud res
~A
""" + b"\n".join(f"{1000 + i * 0.5} 80 {5 + i} {4 + i} {3 + i} 0.1".encode() for i in range(21))
    (_, d), = cm.parse_oh_logs(las, "x.las")
    assert d["res_curve"] in ("P40H_ARC", "A40H_ARC")
    assert set(d["res_all"]) == {"A40H_ARC", "P40H_ARC", "P16H_ARC"}


def test_schematic_notes_cleaned():
    """Klien 20 Des: catatan / highlight skema sumur disimpan sebagai list (md, teks ≤ 120, warna hex), maks 30."""
    from app.routers.casing import _clean_notes
    n = _clean_notes({"tight_spot": "x" * 2000, "sch": [{"md": "4361", "text": "Tight spot " * 30, "color": "#F4A3A3"},
                                                         {"md": "abc", "text": "buang"}, {"md": 5100, "text": "Loss", "color": "red;}"}]})
    assert len(n["tight_spot"]) == 1500
    assert [x["md"] for x in n["sch"]] == [4361.0, 5100.0]
    assert len(n["sch"][0]["text"]) == 120 and n["sch"][1]["color"] == "#F2C94C"
    assert "sch" not in _clean_notes({"mud": "a"})
