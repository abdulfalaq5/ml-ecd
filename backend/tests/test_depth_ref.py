"""Rec 03 / 04 dengan DEPTH berisi TVD (paket klien 11 Des) dan Rec 07 dengan STYP berisi spasi."""
import numpy as np
import pandas as pd
import pytest

from app.core.depth_ref import detect, to_md
from app.ingest.parser import canonicalize, parse_bytes


def _sv():
    """Horizontal: vertikal s.d. 1.000, landing di 2.000 ft MD / 1.600 TVD, lateral s.d. 4.000 ft MD."""
    return pd.DataFrame({"md": [0, 1000, 1500, 2000, 4000], "tvd": [0, 1000, 1400, 1600, 1604.0], "inc": [0, 0, 50, 88, 90.0]})


def _t(top, **c):
    z = np.arange(0.5, top + 0.1, 0.5)
    return pd.DataFrame({"md": z, "tvd": z, **{k: f(z) for k, f in c.items()}})


def test_detect_mw_by_survey_end():
    assert detect(4, _t(1603.5, mw=lambda z: z * 0 + 9), _sv()) == "TVD"
    assert detect(4, _t(3999.5, mw=lambda z: z * 0 + 9), _sv()) == "MD"     # Rec 04 selalu menulis TVD = DEPTH
    assert detect(4, _t(1200, mw=lambda z: z * 0 + 9), _sv()) == "MD"       # tidak cocok keduanya: jangan menebak
    assert detect(4, _t(1603.5, mw=lambda z: z * 0 + 9), None) == "?"


def test_detect_ppfg():
    p = _t(1700, pp=lambda z: z * 0 + 8.6)
    assert detect(3, p, _sv()) == "TVD"
    assert detect(3, p, _sv(), has_md_col=True) == "MD"
    assert detect(3, p.assign(tvd=p["md"] * 0.9), _sv()) == "MD"
    vert = pd.DataFrame({"md": [0, 2000.0], "tvd": [0, 1999.0], "inc": [0, 1.0]})
    assert detect(3, p, vert) == "MD"


def test_mw_to_md_fills_lateral_and_is_stable():
    d = _t(1603.5, mw=lambda z: np.where(z < 1400, 9.0, 9.6))
    m = to_md(4, d, _sv())
    assert m["md"].max() == 4000 and m["mw"].iloc[-1] == 9.6
    first = m.loc[m["mw"] == 9.6, "md"].min()
    assert first == pytest.approx(1500, abs=0.1)
    for _ in range(20):                                                     # survey baru berkali-kali: tidak bergeser
        m = to_md(4, m, _sv())
    assert m.loc[m["mw"] == 9.6, "md"].min() == pytest.approx(first, abs=0.1)


def test_ppfg_to_md_values_follow_tvd():
    d = _t(1604, fg_min=lambda z: 10 + z / 1000)
    d["formation"] = "X"
    m = to_md(3, d, _sv()).set_index("md")
    assert m.loc[1500.0, "fg_min"] == pytest.approx(11.4, abs=1e-3) and m.loc[3000.0, "fg_min"] == pytest.approx(11.602, abs=1e-3)
    assert m.loc[3000.0, "formation"] == "X"


def test_ppfg_extrapolates_below_survey():
    sv = pd.DataFrame({"md": [0, 1000, 2000], "tvd": [0, 1000, 1866.0], "inc": [0, 30, 30.0]})
    m = to_md(3, _t(2299, pp=lambda z: z * 0 + 8.6), sv)
    assert m["md"].max() == pytest.approx(2000 + (2299 - 1866) / np.cos(np.radians(30)), abs=0.1)


def test_rec07_station_type_with_space():
    head = "~V\n VERS. 2.0 :\n~W\n NULL. -999.25 :\n~C\n" + "".join(
        f"{m} .{u} :{d}\n" for m, u, d in [("DEPTH", "ft", "depth"), ("DSVM", "ft", "a"), ("DSVV", "ft", "b"), ("PASS", "----", "c"),
                                           ("DMEA", "ft", "d"), ("STYP", "----", "e"), ("SINC", "DEG", "f"), ("SAZU", "DEG", "g"),
                                           ("SAZC", "DEG", "h"), ("SDLS", "DGHM", "i")])
    body = ("~A\n 200.8 200.8 200.74 -999.25 246.16 Short Collar 2.36 -999.25 100.05 1.18\n"
            " 260.6 260.6 260.47 -999.25 305.24 -999.25 3.85 -999.25 79.15 3.27\n")
    d = canonicalize(parse_bytes("export_las_record_07_x.LAS", (head + body).encode()), "Asia/Jakarta").data
    assert d["inc"].tolist() == [2.36, 3.85] and d["azi"].tolist() == [100.05, 79.15] and d["dls"].tolist() == [1.18, 3.27]
