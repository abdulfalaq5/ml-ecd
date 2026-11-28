import io

import numpy as np
import openpyxl
import pandas as pd
import pytest

from app.core import wellbore as wb


def _bd39_xlsx() -> bytes:
    """Tata letak laporan WBG contoh klien (BD-39): meta, Hole Profile, Tubulars; angka float 'kotor' seperti aslinya."""
    w = openpyxl.Workbook()
    s = w.active
    s["E9"], s["F9"] = "Well Name:", "BD-39"
    s["E13"] = "Hole Profile"
    for c, v in zip("EFGHI", ("Section", "Diameter (in)", "Start MD (ft)", "End MD (ft)", "Length (ft)")):
        s[f"{c}14"] = v
    rows = [("Air Gap", None, 0, 159), ("Water Depth", None, 159, 362), ('20" Conductor', 20, 105, 626),
            ('16" Section', 16.000000000000004, 626, 3040), ('12 ¼" Section', 12.25, 3040, 5528), ('8 ½" Section', 8.5, 5528, 20177)]
    for i, r in enumerate(rows):
        for c, v in zip("EFGH", r):
            s[f"{c}{15 + i}"] = v
    s["E22"] = "Tubulars"
    for c, v in zip("EFGHIJK", ("Casing String", "OD (in)", "ID (in)", "Linear Wt (lbm/ft)", "Grade", "Start MD (ft)", "End MD (ft)")):
        s[f"{c}23"] = v
    cs = [('20" Conductor String', 20, 18.376000000000012, 169.0000000000003, "L-80", 105, 626),
          ("13 ⅜''  Casing String", 13.375000000000007, 12.515, 61, "K55", 105, 3024.9999999999995),
          ('9 5/8" Casing String', 9.625, 8.835, 40, "L80", 108, 5519)]
    for i, r in enumerate(cs):
        for c, v in zip("EFGHIJK", r):
            s[f"{c}{24 + i}"] = v
    s["H36"], s["I36"] = "Created By:", "X"
    b = io.BytesIO()
    w.save(b)
    return b.getvalue()


def test_parse_bd39_and_ratholes():
    g, warn = wb.clean(wb.parse_xlsx(_bd39_xlsx()))
    assert warn == []
    assert g["meta"]["well name"] == "BD-39"
    assert [h["name"] for h in g["holes"]][:2] == ["Air Gap", "Water Depth"]
    assert [h["diameter"] for h in wb.drilled(g)] == [20, 16, 12.25, 8.5]
    assert [c["shoe_md"] for c in g["casings"]] == [626, 3025, 5519]
    rh = wb.ratholes(g)
    assert [(r["top_md"], r["base_md"], r["length_ft"]) for r in rh] == [(3025, 3040, 15), (5519, 5528, 9)]
    assert not any(r["significant"] for r in rh) and wb.case_rathole(g) is None


def test_to_sections_uses_casing_set_above():
    g, _ = wb.clean(wb.parse_xlsx(_bd39_xlsx()))
    rows = wb.to_sections(g, [{"from_md": 3000, "hole_size": 12.25, "pv": 18, "yp": 22, "note": "DDR"}])
    got = [(r["from_md"], r["hole_size"], r["shoe_md"], r["casing_id"]) for r in rows]
    assert got == [(105, 20, None, None), (626, 16, 626, 18.376), (3040, 12.25, 3025, 12.515), (5528, 8.5, 5519, 8.835)]
    assert rows[2]["pv"] == 18 and rows[2]["note"] == "DDR"
    from app.core.sections import clean_sections
    clean_sections(rows)     # lolos validasi section


GW339 = [{"from_md": 0, "hole_size": 12.25, "shoe_md": None}, {"from_md": 630, "hole_size": 8.5, "shoe_md": 630},
         {"from_md": 5354, "hole_size": 8.5, "shoe_md": 5354, "casing_id": 6.276, "since": "2026-11-13T00:00:00+07:00"},
         {"from_md": 5651, "hole_size": 6.125, "shoe_md": 5354, "casing_id": 6.276, "since": "2026-11-13T00:00:00+07:00"}]


def test_from_sections_gw339_rathole_and_roundtrip():
    g, _ = wb.clean(wb.from_sections(GW339, 7142))
    assert [(h["diameter"], h["start_md"], h["end_md"]) for h in g["holes"]] == [(12.25, 0, 630), (8.5, 630, 5651), (6.125, 5651, 7142)]
    assert [(c["od"], c["shoe_md"]) for c in g["casings"]] == [(9.625, 630), (7.0, 5354)]
    rh = wb.case_rathole(g)
    assert (rh["top_md"], rh["base_md"], rh["length_ft"], rh["hole_diameter"]) == (5354, 5651, 297, 8.5)
    rows = wb.to_sections(g, GW339)
    assert [r["from_md"] for r in rows] == [0, 630, 5354, 5651]          # baris berlaku-sejak dipertahankan
    assert rows[3]["since"] == GW339[3]["since"]


def test_validation_errors_and_warnings():
    with pytest.raises(ValueError, match="end MD"):
        wb.clean({"holes": [{"name": "a", "diameter": 8.5, "start_md": 100, "end_md": 50}]})
    with pytest.raises(ValueError, match="ID"):
        wb.clean({"holes": [{"diameter": 8.5, "start_md": 0, "end_md": 50}], "casings": [{"od": 7, "id": 7.5, "shoe_md": 40}]})
    _, warn = wb.clean({"holes": [{"diameter": 12.25, "start_md": 0, "end_md": 500}, {"diameter": 8.5, "start_md": 600, "end_md": 900}],
                        "casings": [{"od": 9.625, "id": 8.835, "shoe_md": 1200}]})
    assert any("celah" in w for w in warn) and any("tidak berada" in w for w in warn)


def test_estimate_since_casing_lands_and_stays():
    t = pd.date_range("2026-11-09", periods=60 * 12, freq="5min", tz="UTC")       # 60 jam
    bit = np.full(len(t), np.nan)
    bit[:12] = 5651                                   # TD 8-1/2"
    bit[12:200] = np.linspace(5651, 15, 188)          # trip out
    bit[200:260] = np.linspace(15, 5000, 60)          # RIH (casing)
    bit[260:] = 5358                                  # casing diam di shoe
    df = pd.DataFrame({"bit_depth": bit, "hole_depth": 5651.0}, index=t)
    s = wb.estimate_since(df, 5354, 5651)
    assert s == t[260]
    df2 = df.copy()
    df2.iloc[260:290, 0] = np.linspace(5358, 5651, 30)   # string lanjut turun ke dasar (mis. wiper trip) = bukan casing
    df2.iloc[290:, 0] = 5651
    assert wb.estimate_since(df2, 5354, 5651) is None


def test_fmt_in():
    assert (wb.fmt_in(13.375), wb.fmt_in(8.5), wb.fmt_in(20), wb.fmt_in(6.125)) == ('13-3/8"', '8-1/2"', '20"', '6-1/8"')
