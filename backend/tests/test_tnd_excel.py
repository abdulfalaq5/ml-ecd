"""Uji pembaca Excel T&D (app/ingest/tnd_excel.py) dengan workbook sintetis berpola sama dengan file klien 24 Des."""
import io

import openpyxl
import pytest

from app.ingest import tnd_excel


def _book(sheets: dict) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(list(r))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_tnd_workbook_model_drilling_trip():
    tla = [(), (), (), (None, "Tripping Load Analysis Outputs"),
           (None, "Bit Depth", "CSG 0.3 OPH 0.3 Trip IN", "Rotate Off Bottom", "CSG 0.3 OPH 0.3 Trip Out"),
           (None, "ft", "1000 lbf", "1000 lbf", "1000 lbf"),
           (None, 0, 25, 25, 25), (None, 100, 39.1, 39.2, 39.3), (None, 200, 43.7, 43.8, 44.0)]
    torque = [(None, "Bit Depth", "Rotate Off Bottom"), (None, "ft", "1000 ft.lbf"), (None, 0, 0), (None, 100, 1.2)]
    drill = [("Drilling Parameter Record Sheet",), (), ("Depth", "Slack Off Weight", "Rotating Weight", "Pick/Up Weight", "Rotary RPM"),
             (504, None, None, None, 30), (539, 56, 60, 62, 40), (600, 60, 62, 64, 60)]
    trip = [("Tripping Hookload Record Sheet",), (), (None, "TRIP #1"), ("Trip Depth", "Trip#1 Slack off", "Trip#1 Pick Up"),
            (4642, None, 145), (4579, None, 144)]
    summ = [(), (None, None, "Well:", None, "BEKA00258 (O-E1-42C)")]
    r = tnd_excel.parse(_book({"Summary": summ, "Tripping Load Analysis": tla, "Off Bottom Torque analysis": torque,
                               "Drilling Data": drill, "Tripping  Data": trip}), "P_BEKA26_0013HW_bha2A_17.5in_Motor9_TnD.xlsm")
    assert r["fmt"] == "tnd-workbook" and r["well"] == "BEKA00258 (O-E1-42C)" and r["hole_size"] == 17.5
    m = {(c["kind"], c["op"]): c for c in r["curves"]}
    assert m[("model", "TOH")]["ff"] == 0.3 and m[("model", "TOH")]["pts"][-1] == [200.0, 44.0]
    assert m[("model", "TIH")]["pts"][1] == [100.0, 39.1] and ("model", "ROB") in m
    assert sum(1 for c in r["curves"] if c["op"] == "ROB") == 1             # kolom torsi (ft.lbf) tidak ikut
    assert m[("drill", "PU")]["pts"] == [[539.0, 62.0], [600.0, 64.0]] and m[("drill", "SO")]["pts"][0] == [539.0, 56.0]
    assert m[("trip", "TOH")]["pts"] == [[4642.0, 145.0], [4579.0, 144.0]] and ("trip", "TIH") not in m


def test_wellplan_drag_blocks_and_calibrate():
    blk = ["Run Measured Depth using:", "Tripping In using:", "Tripping Out using:", "Rotating On Bottom using:",
           "Rotating Off Bottom using:", "Min Wt. Hel. Buckle (Tripping In) using:"]
    hdr = blk + [None] + blk
    ffs = [f"open hole friction factor: {f}" for f in ("0.30",) * 6] + [None] + [f"open hole friction factor: {f}" for f in ("0.40",) * 6]
    units = ["(ft)"] + ["(kip)"] * 5 + [None] + ["(ft)"] + ["(kip)"] * 5
    rows = [("Calibrate", None, "PICK UP", "SLACK OFF", "ROTATE"), (None, None, -1, 0, 6), ("WellPlan Result",), hdr, ffs, units,
            [30, 27, 22.1, 12.1, 22.1, 20, None, 30, 27, 22.1, 12.1, 22.1, 20],
            [530, 51.2, 48.3, 36.8, 46.8, 20, None, 530, 50.7, 48.9, 36.8, 46.8, 20]]
    torque = [hdr, ffs, ["(ft)"] + ["(ft-kip)"] * 5 + [None] + ["(ft)"] + ["(ft-kip)"] * 5, [30] + [0] * 12, [530] + [3] * 12]
    r = tnd_excel.parse(_book({"Drag": rows, "Torque": torque}), "P_PUDU26_02_12.25in TnD Roadmap Rev02.xlsx")
    assert r["fmt"] == "wellplan" and r["hole_size"] == 12.25 and r["calibrate"] == {"TOH": -1.0, "TIH": 0.0, "ROB": 6.0}
    toh = [c for c in r["curves"] if c["op"] == "TOH"]
    assert [c["ff"] for c in toh] == [0.3, 0.4] and toh[1]["pts"] == [[30.0, 22.1], [530.0, 48.9]]
    assert {c["op"] for c in r["curves"]} == {"TOH", "TIH", "ROB"}           # rotating on bottom / buckle / torsi tidak ikut
    assert len(r["curves"]) == 6


def test_not_tnd_file():
    with pytest.raises(ValueError, match="tidak ada tabel model"):
        tnd_excel.parse(_book({"Sheet": [("MD", "Inc"), (100, 1)]}), "survey.xlsx")
    with pytest.raises(ValueError, match="bukan file Excel"):
        tnd_excel.parse(b"not excel", "x.xlsx")


def test_trip_ref_curve_cleans_points():
    """Klien 25 Des: garis trip Paningal sebagai acuan trip berikutnya; titik diurutkan, duplikat MD & nilai aneh dibuang."""
    from fastapi import HTTPException
    from app.routers.trips import TripRefIn, trip_ref_curve
    c, m = trip_ref_curve(TripRefIn(dir="toh", start="2026-12-21T05:41:00+07:00", name="TOH 21 Des",
                                    points=[[1592, 95.4], [504, 67.0], [943, 87.1], [943, 87.2], [800, -5], [700, float("nan")]]))
    assert c["kind"] == "ref" and c["op"] == "TOH" and c["pts"] == [[504.0, 67.0], [943.0, 87.2], [1592.0, 95.4]]
    assert m["dir"] == "TOH" and m["md_min"] == 504 and m["md_max"] == 1592 and m["n"] == 3 and m["start"].startswith("2026-12-20T22:41")
    with pytest.raises(HTTPException):
        trip_ref_curve(TripRefIn(dir="UP", start="2026-12-21T05:41:00Z", points=[[1, 2], [3, 4]]))
    with pytest.raises(HTTPException):
        trip_ref_curve(TripRefIn(dir="TIH", start="2026-12-21T05:41:00Z", points=[[1, 2]]))
