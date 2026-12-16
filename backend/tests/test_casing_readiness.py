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
