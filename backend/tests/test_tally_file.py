"""Pembacaan file pipe / BHA / casing tally (core/tally_file.py) dan string hidraulika dari tally."""
import pytest
import io

import pandas as pd

from app.core import hydraulics as hy
from app.core import tally as tly
from app.core import tally_file as tf


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine="openpyxl") as x:
        for name, rows in sheets.items():
            pd.DataFrame(rows).to_excel(x, sheet_name=name, header=False, index=False)
    return b.getvalue()


def test_inch_fractions():
    assert tf.inch('6 1/2"') == 6.5 and tf.inch("9-5/8") == 9.625 and tf.inch("8.5") == 8.5 and tf.inch(6.75) == 6.75
    assert tf.inch("abc") is None
    assert tf._fmt_in(9.625) == '9-5/8"' and tf._fmt_in(7.0) == '7"'


def test_bha_top_down_reversed_and_metric():
    rows = [["PT XYZ", None, None, None, None], ["BHA #3 8-1/2\" section", None, None, None, None],
            ["No", "Description", "OD (in)", "ID (in)", "Length (m)"],
            [1, "5\" DP", 5, 4.276, 2000], [2, "HWDP", 5, 3, 140.2], [3, "Jar", "6 1/2", 2.75, 9.5],
            [4, "MWD", 6.75, 3.25, 9.1], [5, "Motor", 6.75, 4, 8.8], [6, "PDC Bit 8-1/2\"", 8.5, 2.5, 0.3],
            ["Total", None, None, None, 2167.9]]
    out = tf.parse_file(_xlsx({"BHA 3": rows}), "bha.xlsx")
    assert len(out) == 1 and out[0]["kind"] == "drill" and out[0]["name"] == "BHA 3"
    c = out[0]["components"]
    assert c[0]["name"].startswith("PDC Bit") and c[-1]["name"] == '5" DP'
    assert abs(c[2]["length"] - 9.1 * 3.28084) < 0.01 and c[3]["od"] == 6.5
    assert any("dibalik" in w for w in out[0]["warnings"])
    tly.clean([{k: out[0][k] for k in ("name", "kind", "since", "note", "components")}])   # lolos validasi
    name, items = hy.string_from_tally(out[0])
    # bit ber-blade: annulus memakai OD badan komponen polos di atasnya (motor 6,75"), bukan OD bit 8,5" (BEKA 0259 18 Des)
    assert items[-1][2] is None and items[0][1] == 6.75 and items[0][2] == pytest.approx(0.3 * 3.28084, abs=0.01)


def test_casing_tally_header_od_weight():
    rows = [["CASING TALLY 7\" 26 ppf L-80 BTC", None, None], ["Jt No", "Length (ft)", "Cum. Length (ft)"],
            ["Float shoe", 1.5, 1.5], [1, 40.1, 41.6], [2, 39.8, 81.4], [3, 40.3, 121.7], ["Float collar", 1.2, 122.9],
            [4, 40.0, 162.9], ["TOTAL", None, 162.9]]
    out = tf.parse_file(_xlsx({"Sheet1": rows}), "tally.xlsx")
    t = out[0]
    assert t["kind"] == "casing" and t["name"] == 'Casing 7"'
    assert len(t["components"]) == 6 and t["components"][1]["name"] == "Joint 1" and t["components"][0]["name"] == "Float shoe"
    assert all(c["od"] == 7.0 and c["id"] == 6.276 for c in t["components"])
    assert "L-80" in t["note"] and t["summary"]["length_ft"] == 162.9
    s = tly.summary(tly.clean([{k: t[k] for k in ("name", "kind", "since", "note", "components")}])[0])
    assert s["kind"] == "casing" and s["n"] == 6 and s["id"] == 6.276


def test_csv_and_pick_by_kind():
    csv = "Component;OD;ID;Length\nBit;8.5;2;1\nMotor;6.75;4;30\nDP;5;4.276;\n".encode()
    try:
        tf.parse_file(csv, "x.csv")
    except ValueError:
        pass   # baris DP tanpa panjang dilewati, sisanya tetap terbaca
    out = tf.parse_file(csv, "x.csv")
    assert [c["name"] for c in out[0]["components"]] == ["Bit", "Motor", "DP"]
    assert out[0]["components"][-1]["length"] is None
    ts = [{"name": "Csg", "kind": "casing", "since": None}, {"name": "BHA", "kind": "drill", "since": None}]
    assert tly.pick(ts, None) == 1 and tly.pick(ts, None, "casing") == 0


def _driller_tally_xlsx(well="SIKLADI 00038") -> bytes:
    """Format driller's tally (Greatwall / PHR): OD-ID di tabel Pipe Data, kolom kumulatif berat di kanan."""
    import io as _io
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "BHA#3 - 8,5 BIT"
    rows = [
        ["PT. DRILLING"], ["Tally BHA", None, "Run Date :", "2026-12-05 00:00:00"],
        ["Common Well Name", ":", None, None, None, None, None, well],
        ["Casing ID", ":", 6.625, None, "Last Float Shoe", ":", 862, "ft"],
        ["Pipe Data Section"],
        ["Item", "Grade", "Size (In)", None, "Weight"],
        [None, None, "OD", "ID", "Tool Jt"],
        ["DP", "G-105", 5, 4.27, 19.5], ["HWDP", None, 5, 3, 49.3], ["DC", None, 6.75, 3, 98],
        ["Pipe Information"],
        ["Run #", "Jnt #", "Description", "Jnt Length", "Cum Length", "Top Depth", "Weight In-"],
        [None, None, None, "(feet)", "(feet)", "MD (ft)", "dicator (lbs)"],
        [1, None, '8-½" PDC Bit', 0.8, 0.8, 4782, 18049],
        [2, None, '6-3/4" PM Collar', 8.99, 9.79, 4773, 21498],
        [3, 1, '5" HWDP', 30.86, 40.65, 4742, 24277],
        [4, 1, '5" DRILL PIPE', 31.42, 72.07, 4710, 26000],
        ["Total", None, None, 72.07],
    ]
    for r in rows:
        ws.append(r)
    b = _io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_driller_tally_pipe_data_lookup():
    (t,) = tf.parse_file(_driller_tally_xlsx(), "Tally BHA 8,5 inch.xlsx", "SIKL 038")
    assert t["kind"] == "drill"                                   # 'Casing ID' di kepala bukan casing tally
    assert t["since"] == "2026-12-05T00:00:00"
    c = t["components"]
    assert [x["length"] for x in c] == [0.8, 8.99, 30.86, 31.42]  # baris Total dilewati
    assert c[0]["od"] == 8.5                                      # 8-½"
    assert (c[1]["od"], c[1]["id"], c[1]["ppf"]) == (6.75, 3.0, 98.0)   # collar -> DC
    assert (c[2]["od"], c[2]["id"], c[2]["ppf"]) == (5.0, 3.0, 49.3)    # bukan Weight Indicator
    assert (c[3]["id"], c[3]["ppf"]) == (4.27, 19.5)
    assert any("diperkirakan" in w for w in t["warnings"])        # ID bit tidak tertulis
    assert not any("bukan SIKL" in w for w in t["warnings"])


def test_other_well_sheet_flagged():
    (t,) = tf.parse_file(_driller_tally_xlsx("KOPAR 041"), "tally.xlsx", "SIKL 038")
    assert t["warnings"][0].startswith("lembar ini untuk sumur KOPAR 041")
    assert tf.same_well(["P_SIKL26_001", "SIKLADI 00038"], "SIKL 038") is True


def test_cumulative_weight_column_and_nominal_pipe_id():
    """BEKA 00257: kolom berat = kumulatif klb, ID tidak tertulis (dulu DP 5" jadi ID 2,25" dan 145 lb/ft)."""
    items = [('12 1/4" PDC Bit', 8.5, 1.14, 261.2), ("Motor", 8.25, 29.95, 133.8), ("Telescope (MWD)", 8.25, 27.5, 125.0),
             ('2 x 5" HWDP', 5.0, 60.21, 49.3), ('4 x 5" 19.5 DP', 4.855, 116.0, 19.5), ('10 x 5" HWDP', 5.0, 301.05, 49.3),
             ('6.5" Drill Collar', 6.5, 30.0, 91.3), ('5" 19.50 DP to surface', 4.855, 5000.0, 19.5)]
    cum, rows = 0.0, [["BHA REPORT", None, None, None], ["Description", "OD (in)", "Length (ft)", "Weight"]]
    for n, od, ln, w in items:
        cum += ln * w / 1000
        rows.append([n, od, ln, cum])
    t = tf.parse_file(_xlsx({"BHAReport": rows}), "bha.xlsx")[0]
    c = t["components"]
    assert [round(x["ppf"], 1) for x in c] == [w for *_, w in items]
    assert c[4]["id"] == 4.276 and c[7]["id"] == 4.276 and c[3]["id"] == 3.0
    assert any("kumulatif" in w for w in t["warnings"])


def test_weight_per_ft_not_mistaken_for_cumulative():
    c = [{"name": f"x{i}", "ppf": w, "length": 30.0} for i, w in enumerate([19.5, 49.3, 49.3, 91, 95, 100, 133])]
    assert not tf.uncumulate_ppf(c) and c[0]["ppf"] == 19.5


def _bha(name, bit, since=None, kind="drill"):
    return {"name": name, "kind": kind, "since": since, "components": [
        {"name": f"{bit} PDC Bit", "od": 8.5, "id": 2.8, "length": 1.0}, {"name": "Motor", "od": 8, "id": 3, "length": 29.0},
        {"name": '6-3/4" PWD', "od": 6.75, "id": 3, "length": 8.0}, {"name": "5 DP", "od": 5, "id": 4.276, "length": None}]}


def test_tally_linked_to_section_by_bit_size_and_time():
    ts = [_bha("A", '12-1/4"', "2026-12-01T00:00:00+07:00"), _bha("B", '12 1/4"', "2026-12-10T00:00:00+07:00"),
          _bha("C", '8-1/2"'), _bha("CSG", '12-1/4"', kind="casing")]
    assert tly.for_hole(ts, 12.25)["name"] == "B"
    assert tly.for_hole(ts, 12.25, pd.Timestamp("2026-12-05", tz="UTC"))["name"] == "A"
    assert tly.for_hole(ts, 12.25, pd.Timestamp("2026-11-05", tz="UTC")) is None
    assert tly.for_hole(ts, 8.5)["name"] == "C" and tly.for_hole(ts, 17.5) is None and tly.for_hole(None, 8.5) is None
    assert tly.pwd_offset(ts[0]) == 34.0


def test_casing_tally_three_blocks_side_by_side():
    """Klien 19 Des (KTB583): tabel 'NO | CT | LENGTH | COLLAR | ACCLTV' ×3 berdampingan, catatan di bawah, singkatan sumur."""
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    from app.core import tally_file as tf  # noqa: PLC0415
    rows = [["7\" CASING TALLY SHEET"] + [None] * 14,
            ["RIG : BDSI#21", "WELL  No :", "KTB583", None, None, None, None, None, None, None, None, None, None, None, None],
            ["Size", 7, "inch", "Weight", 23, "ppf", "Csg ID", 6.306, "Inch", None, None, None, None, None, None],
            ["NO", "CT", "LENGTH", "COLLAR", "ACCLTV"] * 2 + ["NO", None, "LENGTH", "COLLAR", "ACCLTV"],
            ["jts", None, "feet", "depth", "depth"] * 3]
    n = 4
    for i in range(n):
        a = ["FS" if i == 0 else i, None, 1.45 if i == 0 else 38.7, np.nan, np.nan]
        b = [n + i, None, 38.6, np.nan, np.nan]
        c = [2 * n + i, None, 38.5 if i < 2 else None, np.nan, np.nan]
        rows.append(a + b + c)
    rows.append(["2 EA CT", None, 2102.2, None, None, " EA CT", None, 2206.1, None, None, "3 EA CT", None, 1394.2, None, None])
    rows.append(["NOTE :", None, 149, None, None] + [None] * 10)
    t = tf._sheet(pd.DataFrame(rows, dtype=object), "FS 5699", "tally.xlsx", "KOTABATAK 00583")
    c = t["components"]
    assert [x["name"] for x in c][:2] == ["FS", "Joint 1"] and len(c) == 4 + 4 + 2
    assert abs(t["summary"]["length_ft"] - (1.45 + 3 * 38.7 + 4 * 38.6 + 2 * 38.5)) < 0.1
    assert all(x["id"] == 6.306 for x in c) and t["other_well"] is False
    assert tf.same_well(["KTB571"], "KOTABATAK 00583") is False and tf.same_well(["KTB583"], "KOTABATAK 00583") is True
