"""Uji parser terhadap potongan file asli (4 format). Jalankan: docker compose exec backend pytest -q"""
from pathlib import Path

import pandas as pd
import pytest

from app.ingest.parser import canonicalize, parse_bytes

FX = Path(__file__).parent / "fixtures"
# fixtures = potongan file asli klien, sengaja tidak ada di GitHub (.gitignore) -> test dilewati bila tidak ada
pytestmark = pytest.mark.skipif(not FX.is_dir(), reason="fixtures data klien tidak tersedia (tidak di-commit)")


def load(name):
    return canonicalize(parse_bytes(name, (FX / name).read_bytes()), "Asia/Jakarta")


def test_navita_rec01_time():
    pt = load("export_las_record_01_21-11-2026_120513.LAS")
    assert pt.fmt == "las-navita" and pt.record == 1 and pt.basis == "time"
    d = pt.data
    assert len(d) > 10
    assert {"ts", "bit_depth", "hookload", "spp", "flow_in"} <= set(d.columns)
    assert str(d["ts"].dt.tz) == "UTC"
    assert d["ts"].is_monotonic_increasing


def test_navita_rec02_ecd_label():
    pt = load("export_las_record_02_21-11-2026_120417.LAS")
    assert pt.record == 2
    assert "ecd" in pt.data.columns
    ecd = pt.data["ecd"].dropna()
    assert ecd.empty or ecd.between(7, 20).all()


@pytest.mark.parametrize("name", ["rig_sample.las", "rig_sample.csv"])
def test_rig_formats(name):
    pt = load(name)
    assert pt.record == 1 and pt.basis == "time"
    d = pt.data
    assert len(d) >= 20
    for c in ("bit_depth", "hookload", "torque", "spp", "flow_in"):
        assert c in d.columns, c
    # ECD = 0 pada file rig berarti tidak terukur -> NaN
    if "ecd" in d:
        assert not (d["ecd"] == 0).any()
    # dtsrv/TIME dianggap WIB -> UTC (07:45 WIB = 00:45 UTC)
    first = d["ts"].iloc[0]
    assert first.tz is not None


def test_csv_wib_to_utc():
    pt = load("rig_sample.csv")
    assert pt.data["ts"].iloc[0] == pd.Timestamp("2026-11-06 00:45:12", tz="UTC")


def test_rig_las_equals_csv():
    """LAS rig menulis 0 sebagai -999.25; hasil kanonik harus sama dengan CSV pasangannya."""
    a = load("rig_sample.las").data.set_index("ts")
    b = load("rig_sample.csv").data.set_index("ts")
    j = a.join(b, lsuffix="_las", rsuffix="_csv", how="inner")
    assert len(j) >= 20
    for c in ("flow_in", "rpm", "wob", "spp", "hookload"):
        assert (j[f"{c}_las"].fillna(-1) - j[f"{c}_csv"].fillna(-1)).abs().max() < 0.01, c


def test_rec04_uses_depth_index():
    pt = load("export_las_record_04_sample.LAS")
    assert pt.record == 4 and pt.basis == "depth"
    assert len(pt.data) > 10 and pt.data["md"].notna().all() and (pt.data["mw"] > 0).all()


def test_ascii_rec08_not_rig():
    """Rec 08 (LWD) ASCII tidak boleh terbaca sebagai Rec 01 (bug: data LWD tercampur ke data rig)."""
    pt = load("export_ascii_record_08_sample.csv")
    assert pt.record == 8


def test_ascii_rec01_compact_timestamp():
    """dtsrv ASCII = yyyymmddHHMMSS (WIB) -> UTC."""
    pt = load("export_ascii_record_01_sample.csv")
    assert pt.fmt == "csv-navita" and pt.record == 1
    assert pt.data["ts"].iloc[0] == pd.Timestamp("2026-11-04 17:00:00", tz="UTC")
    assert pt.data["bit_depth"].notna().all()


def test_empty_las_is_skipped_not_error():
    from app.ingest.parser import EmptyFile
    with pytest.raises(EmptyFile):
        load("export_las_record_03_time_empty.LAS")


def test_template_las_numeric_and_ecd():
    """Template BEKA (Rec 01 + ECD, spasi): dibaca numerik langsung, waktu digabung dari 2 token."""
    pt = load("beka_template_sample.LAS")
    assert pt.record == 1 and pt.fmt == "las-navita"
    assert pd.api.types.is_float_dtype(pt.raw["DBTM"])
    assert pt.data["ts"].iloc[0] == pd.Timestamp("2026-06-10 17:00:00", tz="UTC")
    assert "ecd" in pt.data and "flow_in" in pt.data and pt.data["flow_in"].notna().all()


def test_ascii_headers_with_units_are_mapped():
    """Header ASCII membawa satuan ('Mud Flow In (gpm)'); flow_in wajib terpetakan (fitur utama model)."""
    pt = load("export_ascii_record_01_sample.csv")
    for c in ("flow_in", "active_pit", "gain_loss", "spp", "hookload"):
        assert c in pt.mapped, c
    assert pt.mapped["flow_in"] == "Mud Flow In (gpm)"
    assert pt.mapped["flow_out_pct"] == "Mud Flow Out %"  # bukan 'Mud Flow Out (avg)' (bbl)


def test_torque_lbf_ft_converted_to_kft_lb():
    """Export Rec 01 BLSE-055 menulis TORQUE dalam lbf.ft; harus jadi kft·lb seperti file lain."""
    name = "export_las_record_01_21-11-2026_120513.LAS"
    raw = (FX / name).read_bytes()
    base = canonicalize(parse_bytes(name, raw), "Asia/Jakarta").data
    if "torque" not in base or base["torque"].dropna().empty:
        pytest.skip("fixture tanpa torque")
    txt = raw.decode("latin-1")
    import re
    m = re.search(r"^(TORQUE\s+)\.(\S+)", txt, flags=re.M)
    assert m, "kurva TORQUE tidak ada di header fixture"
    # tulis ulang satuan + nilai ×1000 di blok data tidak praktis; cukup pastikan faktor satuan diterapkan
    alt = txt[:m.start(2)] + "lbf.ft" + txt[m.end(2):]
    conv = canonicalize(parse_bytes(name, alt.encode("latin-1")), "Asia/Jakarta").data
    pd.testing.assert_series_equal(conv["torque"], base["torque"] * 1e-3, check_names=False)


def test_unit_factor_table():
    from app.ingest.parser import _unit_factor
    assert _unit_factor("torque", "lbf.ft") == 1e-3 and _unit_factor("torque", "ft-lbf") == 1e-3
    assert _unit_factor("torque", "kft.lb") == 1.0 and _unit_factor("torque", "klbf.ft") == 1.0
    assert _unit_factor("wob", "lbf.ft") == 1.0


def _rec04_las(depth_unit: str, rows: list[tuple[float, float, float]]) -> bytes:
    head = f"""~VERSION INFORMATION
 VERS.   2.0 :CWLS
 WRAP.   NO  :One line
~WELL INFORMATION
 NULL .   -999.25 :NULL VALUE
 WELL .   TEST-1  :WELL
~CURVE INFORMATION
DEPTH     .{depth_unit}   :depth
WID       .----  :Well Identifier
MDPPFG    .ft    :MD PPFG
TVD       .ft    :TVD PPFG
MUDWEIGHT .ppg   :Mud Weight (ppg)
~A
"""
    return (head + "\n".join(f" {d} -999.25 -999.25 {tv} {mw}" for d, tv, mw in rows) + "\n").encode()


def test_depth_index_labelled_m_but_ft():
    """Navita MINA-2223 (29 Nov): DEPTH '.m' padahal ft (DEPTH 30 = TVD 30 ft) → jangan dikali 3,28."""
    from app.ingest.parser import canonicalize, parse_bytes
    rows = [(30.0 + i, 30.0 + i, 8.8) for i in range(10)]
    pt = canonicalize(parse_bytes("export_las_record_04.las", _rec04_las("m", rows)), "Asia/Jakarta")
    assert pt.data["md"].iloc[0] == 30.0
    # klien 10 Des: export Navita basis depth selalu dibaca apa adanya, walau kolom lain menunjukkan meter
    rows_m = [(10.0 + i, round((10.0 + i) * 3.28084, 2), 8.8) for i in range(10)]
    pt = canonicalize(parse_bytes("export_las_record_04.las", _rec04_las("m", rows_m)), "Asia/Jakarta")
    assert pt.data["md"].iloc[0] == 10.0 and any(n[1] == "Satuan DEPTH" for n in pt.notes)


def test_rec01_depth_index_labelled_m_but_ft_vs_hole_depth():
    """Navita MINA-2223 Rec 01 basis depth (30 Nov): DEPTH '.m' padahal ft, TVD kosong → pembanding DMEA/DBTM (ft).
    DEPTH 900 tidak boleh jadi 2.953 ft."""
    from app.ingest.parser import canonicalize, parse_bytes

    def las(rows):
        head = """~VERSION INFORMATION
 VERS.   2.0 :CWLS
 WRAP.   NO  :One line
~WELL INFORMATION
 NULL .   -999.25 :NULL VALUE
 WELL .   TEST-1  :WELL
~CURVE INFORMATION
DEPTH .m     :depth
DBTM  .ft    :Bit Depth (ftMD)
DBTV  .ft    :Depth Bit (vt)
DMEA  .ft    :Hole Depth (ftMD)
SPP   .psi   :Standpipe Pressure (psi)
~A
"""
        return (head + "\n".join(f" {d} {b} -999.25 {h} 500" for d, b, h in rows) + "\n").encode()

    rows = [(d, d + 0.2, d + 0.2) for d in [0.0, 0.25, 0.5] + [10.0 + 0.25 * i for i in range(3600)]]
    pt = canonicalize(parse_bytes("export_las_record_01_30-11-2026.LAS", las(rows)), "Asia/Jakarta")
    assert pt.record == 1 and pt.basis == "depth"
    assert abs(pt.data["md"].max() - 909.75) < 1e-6


def _las_wid(is_time):
    first = ["dtsrv .timestamp", "DEPTH .ft"][not is_time]
    head = "~VERSION\n VERS. 2.0 : v\n~CURVE INFORMATION\n" + "".join(
        f"{c} : {c}\n" for c in (first, "WID .----", "SKNO .----", "RID .----", "SQID .----", "DATE .----",
                                 "TIME .----", "DMEA .ft", "SPP .psi", "ECD .ppg"))
    idx = (["2026-11-28 08:03:00", "2026-12-01 23:59:55"] if is_time else ["540.0", "3180.0"])
    return (head + "~A\n"
            + f" {idx[0]}  -999.25  -999.25  2  -999.25  -999.25  -999.25  542.0  900.0  9.1\n"
            + f" {idx[1]}  MINA02223 (3D-33D) 0  2  9796  2026-12-01  23:58:58  3176.0  1100.0  9.9\n").encode()


def test_wid_with_space_keeps_rows_and_columns():
    for is_time in (True, False):
        pt = parse_bytes("export_las_record_02_x.LAS", _las_wid(is_time))
        assert len(pt.raw) == 2
        assert pd.to_numeric(pt.raw["DMEA"]).tolist() == [542.0, 3176.0]
        assert pd.to_numeric(pt.raw["SPP"]).tolist() == [900.0, 1100.0]
        assert pd.to_numeric(pt.raw["ECD"]).tolist() == [9.1, 9.9]


def test_survey_depth_labelled_m_but_ft_horizontal():
    """Navita MINA-2223 Rec 07 (8 Des): DEPTH '.m' padahal ft; sumur horizontal (TVD ≠ MD) → pembanding DSVM (ft).
    DEPTH 4.330 tidak boleh jadi 14.206 ft."""
    from app.ingest.parser import canonicalize, parse_bytes
    head = """~VERSION INFORMATION
 VERS.   2.0 :CWLS
 WRAP.   NO  :One line
~WELL INFORMATION
 NULL .   -999.25 :NULL VALUE
 WELL .   TEST-1  :WELL
~CURVE INFORMATION
DEPTH .m     :depth
DSVM  .ft    :Depth Svy reading (meas)
DSVV  .ft    :Depth Svy reading (vert)
SINC  .deg   :Svy Inclination
SAZC  .deg   :Svy Azimuth (corrected)
~A
"""
    rows = [(3204.5, 3204.63, 2285.92), (3267.5, 3267.6, 2286.09), (3327.0, 3327.19, 2286.45), (4330.0, 4330.06, 2283.55)]
    las = (head + "\n".join(f" {d} {m} {v} 90.0 283.0" for d, m, v in rows) + "\n").encode()
    pt = canonicalize(parse_bytes("export_las_record_07.las", las), "Asia/Jakarta")
    assert pt.data["md"].max() == 4330.06


def test_navita_depth_m_label_read_as_is():
    """Klien 10 Des: Rec 03/04/07 Navita basis depth berlabel 'm' tanpa kolom pembanding ft → tetap apa adanya."""
    from app.ingest.parser import canonicalize, parse_bytes
    head = """~VERSION INFORMATION
 VERS.   2.0 :CWLS
 WRAP.   NO  :One line
~WELL INFORMATION
 NULL .   -999.25 :NULL VALUE
 WELL .   TEST-1  :WELL
~CURVE INFORMATION
DEPTH     .m     :depth
TVD       .m     :TVD PPFG
MUDWEIGHT .ppg   :Mud Weight (ppg)
~A
"""
    las = (head + "\n".join(f" {d} {d} 9.0" for d in (500.0, 1000.0, 1780.5)) + "\n").encode()
    pt = canonicalize(parse_bytes("export_las_record_04.las", las), "Asia/Jakarta")
    assert pt.data["md"].max() == 1780.5 and pt.data["tvd"].max() == 1780.5


def test_steering_sheet_and_drilling_parameter_skipped():
    """Lembar slide / rotate (KB 579, KOPAR 51) dulu terbaca sebagai Rec 01 atau gagal dengan error isoformat."""
    import datetime as dt
    import io

    import pandas as pd
    import pytest

    from app.ingest.parser import EmptyFile, parse_bytes
    for head in (["Date", "Start Time", "End Time", "MD From", "MD To", "Operation Mode", "TF Angle", "WOB"],
                 ["Date", "Time", "x", "Depth", "y", "Drilling Mode", "Toolface", "RPM"]):
        b = io.BytesIO()
        rows = [["Well", "X"] + [None] * 6, head] + [[dt.datetime(2026, 8, 9), dt.time(2, 53), dt.time(3, 32), 1942 + i, 1973 + i, "Rotary", 10, 40] for i in range(5)]
        pd.DataFrame(rows).to_excel(b, header=False, index=False)
        with pytest.raises(EmptyFile, match="Steering Sheet"):
            parse_bytes("P_X_12.25in HS.xlsx", b.getvalue())
