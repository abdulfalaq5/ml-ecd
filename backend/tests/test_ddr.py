from datetime import datetime

import pytest

from app.ingest import ddr

HEAD = ["Start Time", "End Time", "Dur\n(hr)", "Phase", "Activity", "Depth End\n(MD)\n(ftKB)", "Com", "UE\nRef\nNo."]


def _rows(*r):
    return ddr.with_times(ddr.table_rows([["Time Log"] + [None] * 7, HEAD, *r]), datetime(2026, 11, 17))


def test_time_log_rows_shifted_last_row_and_next_table():
    r = _rows(["12:00", "20:00", "8.00", "PROD", "DRL\nCMT", "5,651", "a", None],
              ["22:00", None, None, "2.00", "PROD", "MIX", None, "catatan panjang di kolom bergeser"],
              ["Kick Date", None, None, "", "", "", "Time of Kick", None], ["01:00", "02:00", "1.00", "", "", "", "bukan time log", None])
    assert len(r) == 2 and r[0]["activity"] == "DRLCMT" and r[0]["depth"] == 5651
    assert r[1]["com"].startswith("catatan") and r[1]["t1"] == datetime(2026, 11, 18)
    assert ddr.table_rows([["Mud Checks"], ["Date"]]) == []


def test_events_from_remarks():
    com = ("PJSM. Ream down.\n- Found pressure spike to 3000 psi, overpull 103\nklbs, stall TDS at depth 5386 ftMD\n"
           "• Observed No Dynamic loss during CHC\n- Observe well static (no staic loss & no dynamic\nloss)\n- Avoid swab kick\n"
           "-D167A Fluid Loss Control Agent-1 :646 LB\n- Installed pitcher nipple, killing line\n- wait 0.5 hrs (sloughing check)\n"
           "- Ream from 5407' MD to 5440' MD. Continue with low RPM, partial loss 15 bph at 5470' MD\n"
           "===AFTER MIDNIGHT===\n- Got overpull 25 Klbs at 5411 ftMD")
    e = ddr.events(_rows(["12:00", "20:00", "8.00", "PROD", "REAM", "5,651", com, None]))
    assert [(x["category"], x["level"], x["md"]) for x in e] == [("Tight hole / sloughing", "WARNING", 5386.0), ("Loss", "WARNING", 5470.0)]
    assert [x["summary"] for x in e] == ["Overpull 103 klb, pressure up to 3000 psi, TDS stall @ 5386 ft", "Loss 15 bph @ 5470 ft"]
    assert e[0]["onset"] == datetime(2026, 11, 17, 12) and "overpull 103 klbs" in e[0]["evidence"]


def test_one_event_per_symptom_per_activity():
    """Butir berulang digabung: satu ringkasan, kalimat asli tetap lengkap, level tertinggi dipakai."""
    com = ("- Got overpull 25 Klbs at 5411 ftMD\n- Got overpull 50 Klbs at 5354 ftMD\n- String stuck at 5300 ft\n"
           "- Found major sloughing, increase MW from 9.7 ppg to 10.0 ppg")
    e = ddr.events(_rows(["12:00", "20:00", "8.00", "PROD", "TOH", "5,651", com, None]))
    assert [(x["category"], x["level"], x["md"]) for x in e] == [("Tight hole / sloughing", "WARNING", 5411.0), ("Stuck", "STUCK", 5300.0)]
    assert e[0]["summary"] == "Overpull 25–50 klb, major sloughing, MW 9.7 → 10 ppg @ 5354–5411 ft" and e[1]["summary"] == "Stuck @ 5300 ft"
    assert e[0]["evidence"].count("\n") == 2 and "5354 ftMD" in e[0]["evidence"]


def test_summary_falls_back_to_sentence():
    assert ddr.summarize("Loss", ["Continue drilling. Lost circulation, pump LCM"], []) == "Lost circulation, pump LCM"


@pytest.mark.parametrize("text,cat", [
    ("String stuck at 5000 ft", "Stuck"), ("Suspect differential sticking", "Differential sticking"), ("Observed influx 5 bbl", "Influx"),
    ("Lost circulation, pump LCM", "Loss"), ("Pipe not stuck, continue", None), ("Tightened all bolts, install spike", None),
])
def test_symptoms(text, cat):
    r = ddr.find_symptom(text)
    assert (r[0] if r else None) == cat


def test_same_well():
    h = "Balam Se Balam Se 00056 N1-O-63B BLSE00056 Class 2"
    assert ddr.same_well(h, "BLSE 0056") and not ddr.same_well(h, "BEKA-254") and not ddr.same_well(h, "BLSE 0057")
    assert ddr.same_well("Bekasap Bekasap 00254 O-E1-56 BEKA00254 Class 2", "BEKA-254")


def test_not_a_ddr():
    with pytest.raises(Exception):
        ddr.parse_ddr(b"bukan pdf")
