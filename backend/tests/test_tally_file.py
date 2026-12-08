"""Pembacaan file pipe / BHA / casing tally (core/tally_file.py) dan string hidraulika dari tally."""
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
    assert items[-1][2] is None and items[0][1] == 8.5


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
