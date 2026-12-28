"""Geser kedalaman PPFG per marker formasi (klien 28 Des, BEKA 0259 top LWD)."""
import numpy as np
import pandas as pd
import pytest

from app.core import ppfg_shift
from app.core.data import interp


def _ppfg():
    md = np.arange(0.0, 3001.0, 10.0)
    fg = np.select([md < 1000, md < 2000], [14.0, 12.0], 10.5)
    form = [None] * len(md)
    for name, top in (("T_TEL", 0.0), ("T_DURI", 1000.0), ("T_MN2420_S", 2000.0)):
        form[int(top // 10)] = name
    return pd.DataFrame({"md": md, "tvd": md * 0.9, "pp": 8.6, "sfg": 9.0, "fg_min": fg, "fg_max": fg + 1,
                         "shmax": np.nan, "obg": np.nan, "formation": form})


def test_values_follow_actual_tops_and_cased_part_stays():
    df = _ppfg()
    sv = pd.DataFrame({"md": [0.0, 3200.0], "tvd": [0.0, 2880.0]})
    out, info = ppfg_shift.shift(df, [{"name": "T_DUR", "md_plan": 1001, "md_actual": 1050},      # awalan T_DURI
                                      {"name": "T_MN2420_S", "md_plan": 1999, "md_actual": 2100},
                                      {"name": "LP", "md_plan": 2500, "md_actual": 2530}], sv)
    assert [m["ppfg_name"] for m in info["markers"]] == ["T_DURI", "T_MN2420_S", None]
    assert info["markers"][0]["plan_md"] == 1000.0               # MD rencana top formasi diambil dari PPFG
    assert info["fixed"]["name"] == "T_TEL"
    assert len(out) == len(df)
    for c in ("pp", "sfg", "fg_min", "fg_max"):
        assert np.allclose(out[c].to_numpy(), df.sort_values("md")[c].to_numpy())          # nilai tidak berubah
    f = lambda m: float(interp([m], out["md"], out["fg_min"])[0])
    assert f(1035) == pytest.approx(14.0) and f(1060) == pytest.approx(12.0)                # T_DURI turun ke 1.050
    assert f(2085) == pytest.approx(12.0) and f(2110) == pytest.approx(10.5)                # T_MN2420_S turun ke 2.100
    assert out["md"].iloc[0] == 0.0                                                          # di atas: tetap
    assert out["md"].iloc[-1] == pytest.approx(3030.0)                                       # di bawah LP: +30
    assert out["md"].is_monotonic_increasing
    assert np.allclose(out["tvd"], out["md"] * 0.9, atol=0.01)                              # TVD dari survey
    assert out.loc[out["formation"] == "T_DURI", "md"].iloc[0] == pytest.approx(1050.0)


def test_unchecked_and_crossing_markers():
    df = _ppfg()
    mk = [{"name": "T_MN2420_S", "md_actual": 2100}, {"name": "Start PP", "md_plan": 2050, "md_actual": 2090}]
    with pytest.raises(ValueError, match="hapus centang"):
        ppfg_shift.shift(df, mk)
    mk[1]["use"] = False
    out, info = ppfg_shift.shift(df, mk)
    assert [m["name"] for m in info["markers"]] == ["T_MN2420_S"]
    with pytest.raises(ValueError, match="isi MD rencana"):
        ppfg_shift.shift(df, [{"name": "LP", "md_actual": 2600}])


def test_suffix_name_does_not_match_shorter_top():
    tops = ppfg_shift.ppfg_tops(_ppfg())
    assert ppfg_shift.match_top("T_MN2420_S2", tops) is None
    assert ppfg_shift.match_top("t_mn2420_s", tops)["name"] == "T_MN2420_S"


def test_tvd_below_survey_keeps_offset_at_survey_end():
    df = _ppfg()
    sv = pd.DataFrame({"md": [0.0, 2500.0], "tvd": [0.0, 2255.0]})                 # 5 ft lebih dalam dari rencana di ujung
    out, info = ppfg_shift.shift(df, [{"name": "T_MN2420_S", "md_actual": 2100}], sv)
    assert info["survey_end_md"] == 2500.0
    last = out.iloc[-1]
    # baris lama MD 2400 → baru 2500 (geser +100) tepat di ujung survey; TVD lama 2160, survey 2255 → selisih +95
    assert last["tvd"] == pytest.approx(3000 * 0.9 + 95, abs=0.01)
