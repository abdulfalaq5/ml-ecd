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


def test_trip_ref_input_cleans_points():
    """Klien 25 Des: garis trip Paningal sebagai acuan trip berikutnya; titik diurutkan, duplikat MD & nilai aneh dibuang."""
    from fastapi import HTTPException
    from app.routers.trips import TripRefIn, trip_ref_input
    m, pts = trip_ref_input(TripRefIn(dir="toh", start="2026-12-21T05:41:00+07:00", md_from=1651, md_to=504,
                                      points=[[1592, 95.4], [504, 67.0], [943, 87.1], [943, 87.2], [800, -5], [700, float("nan")]]))
    assert pts == [[504.0, 67.0], [943.0, 87.2], [1592.0, 95.4]]
    assert m["dir"] == "TOH" and m["start"].startswith("2026-12-20T22:41") and m["md_from"] == 1651
    with pytest.raises(HTTPException):
        trip_ref_input(TripRefIn(dir="UP", start="2026-12-21T05:41:00Z", points=[[1, 2], [3, 4]]))
    with pytest.raises(HTTPException):
        trip_ref_input(TripRefIn(dir="TIH", start="2026-12-21T05:41:00Z", points=[[1, 2]]))


def test_trip_numbering_per_direction_and_hole():
    """Wiper trip ke shoe TOH#1 → TIH#1 → ganti BHA TIH#2 → TOH#2; lubang baru mulai dari #1; yang dihapus tidak dihitung."""
    from app.core import trip_refs as trf
    M = lambda d, t, h=17.5, **k: {"dir": d, "start": f"2026-12-{t}:00+00:00", "hole_size": h, **k}  # noqa: E731
    metas = [M("TIH", "22T03:00"), M("TOH", "21T22:41"), M("TOH", "22T10:00"), M("TIH", "22T06:00"),
             M("TOH", "22T01:00", deleted=True), M("TOH", "26T01:00", 12.25)]
    assert trf.number(metas) == [1, 1, 2, 2, 0, 1]
    m = {**metas[1], "no": 1, "md_from": 1651, "md_to": 504}
    assert trf.ref_name(m) == 'TOH#1 17.5" · 22 Des 05:41 · 1.651 → 504 ft'


def test_auto_pick_only_complete_unsaved_trips():
    from app.core import trip_refs as trf
    T = lambda h: f"2026-12-21T{h}:00+00:00"  # noqa: E731
    trips = [{"trip": 0, "dir": "TOH", "start": T("01:00"), "end": T("04:00"), "stands": 20, "label": "dp", "md_from": 1651, "md_to": 504},
             {"trip": 1, "dir": "TIH", "start": T("05:00"), "end": T("07:00"), "stands": 12, "label": "casing"},
             {"trip": 2, "dir": "TIH", "start": T("08:00"), "end": T("09:00"), "stands": 3, "label": "dp"},
             {"trip": 3, "dir": "TIH", "start": T("10:00"), "end": T("11:50"), "stands": 20, "label": "cleanout"}]
    st = [{"trip": 0, "dir": "TOH", "md": 1600 - 60 * i, "hk_base": 95 - i} for i in range(20)] + \
         [{"trip": 3, "dir": "TIH", "md": 500 + 60 * i, "hk_base": 60 + i} for i in range(20)]
    lo, hi = T("00:00"), T("12:00")
    got = trf.pick_auto(trips, st, lo, hi, lo, hi, [])
    assert [m["dir"] for m, _ in got] == ["TOH"] and len(got[0][1]) == 20      # casing, < 5 stand, belum selesai → lewati
    assert trf.pick_auto(trips, st, T("01:05"), hi, lo, hi, []) == []          # terpotong di awal rentang
    assert trf.pick_auto(trips, st, lo, hi, lo, hi, [{"dir": "TOH", "start": T("01:10"), "end": T("03:50"), "deleted": True}]) == []
    later = trf.pick_auto(trips, st, lo, "2026-12-21T13:00:00+00:00", lo, "2026-12-21T13:00:00+00:00", [got[0][0]])
    assert [m["dir"] for m, _ in later] == ["TIH"]                               # wiper trip pompa (clean-out) tetap acuan
