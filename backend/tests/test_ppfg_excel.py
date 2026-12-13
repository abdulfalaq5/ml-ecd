"""Upload Excel PPFG: template manual per interval MD dan Stress Profile (TVD) — klien 13 Des, LIBO SE 91."""
import io

import pandas as pd
import pytest

from app.core import depth_ref
from app.ingest.parser import EmptyFile
from app.ingest.ppfg_excel import read_ppfg_excel

HEAD = ["MD atas (ft)", "MD bawah (ft)", "PP (ppg)", "SFG (ppg)", "FG min (ppg)", "FG max (ppg)", "Formasi"]
EXAMPLE = [HEAD, [0, 1500, 8.4, 8.6, 12.5, 13.5, "Formasi A"], [1500, 3000, 8.5, 8.9, 13, 14, "Formasi B"]]
SV = pd.DataFrame({"md": [0.0, 1000.0, 5000.0], "tvd": [0.0, 1000.0, 4800.0], "inc": [0.0, 18.0, 18.0]})


def xlsx(**sheets) -> bytes:
    b = io.BytesIO()
    with pd.ExcelWriter(b) as w:
        for k, rows in sheets.items():
            pd.DataFrame(rows).to_excel(w, sheet_name=k, header=False, index=False)
    return b.getvalue()


def test_manual_template_low_pp():
    b = xlsx(Isi=[HEAD, [3000, "3,500", "8,47", 11.1, 14.5, 16, "T_PTA"], [3500, 3600, 1.67, 9.1, 12.1, 15.7, "T_BK5350"]], Contoh=EXAMPLE)
    pt = read_ppfg_excel("ppfg.xlsx", b, SV)
    assert pt.record == 3 and pt.mapped["depth_ref"] == "MD"
    assert pt.data["pp"].tolist() == [8.47, 8.47, 1.67, 1.67]
    assert pt.data["md"].max() == 3600 and pt.data["tvd"].notna().all()


def test_manual_error_names_excel_row():
    b = xlsx(Isi=[HEAD, [3614, 6103, 8.47, 11.1, 14.5, 16, "A"], [None] * 7, [6103, 653, 8.66, 7.28, 14.55, 17.45, "T_BST"]])
    with pytest.raises(ValueError, match=r"Baris 4: MD bawah \(653\)"):
        read_ppfg_excel("ppfg.xlsx", b, None)


def test_empty_template_never_reads_example_sheet():
    with pytest.raises(EmptyFile, match="belum diisi"):
        read_ppfg_excel("ppfg.xlsx", xlsx(Isi=[HEAD], Contoh=EXAMPLE), None)
    assert read_ppfg_excel("ppfg.xlsx", xlsx(Contoh=EXAMPLE), None) is None


def _profile():
    rows = [["TVD", "PP", "FG", "SFG", "SHMAX", "TVD", "OBG", None, "Summary"]]
    for k in range(2001):
        z = 2000 + k
        sand = 3000 <= z < 3100
        rows.append([z, 1.43 if sand else 8.66, 12.0 if sand else 15.3, 0.0 if sand else 9.0, 16.0, 100 + 2 * k, 10 + k / 500, None, None])
    return rows


def test_stress_profile_maps_tvd_to_md():
    pt = read_ppfg_excel("Stress Profile.xlsx", xlsx(Sheet1=_profile()), SV)
    assert pt.record == 3 and pt.mapped["depth_ref"] == "TVD" and len(pt.data) == 2001
    assert "fg_max" not in pt.data and pt.data["obg"].notna().any()
    md = depth_ref.to_md(3, pt.data, SV)
    sand = md[md["pp"] < 2]
    # TVD 3000–3100 → MD 1000 + (z − 1000) × 4000/3800
    assert sand["md"].min() == pytest.approx(3105.3, abs=2) and sand["md"].max() == pytest.approx(3210.5, abs=2)
    assert sand["fg_min"].min() == pytest.approx(12.0) and sand["sfg"].min() == 0


def test_stress_profile_wrong_unit_and_other_files():
    bad = [r if i == 0 else [r[0], r[1], r[2] * 0.052, *r[3:]] for i, r in enumerate(_profile())]
    with pytest.raises(ValueError, match="bukan ppg"):
        read_ppfg_excel("s.xlsx", xlsx(S=bad), None)
    survey = xlsx(S=[["MD", "Inc", "Azi", "TVD"], [0, 0, 0, 0], [100, 1, 10, 99.9]])
    assert read_ppfg_excel("survey.xlsx", survey, None) is None
    assert read_ppfg_excel("ppfg.csv", b"x", None) is None
