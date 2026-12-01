"""Kriteria alert di laporan: filter level/jenis, ringkasan per jenis, tanpa batas 60 diam-diam."""
from app.anomaly import detectors as dt
from app.reports.report import alert_section


def det(i, key, level, md=1000.0):
    t = f"2026-11-17T{i // 60:02d}:{i % 60:02d}:00+00:00"
    return {"detector": key, "label": dt.LABELS[key], "level": level, "start": t, "end": t, "md": md + i}


def test_filter_counts_and_no_silent_cap():
    dets = [det(i, "tag", "ADVISORY") for i in range(300)] + [det(300 + i, "packoff", "WARNING") for i in range(40)]
    s = alert_section(dets, None, {})
    assert s["detections_total"] == 340 and s["detections_shown"] == 340 and len(s["detections"]) == 340
    s = alert_section(dets, {"min_level": "WARNING"}, {})
    assert s["detections_shown"] == 40 and s["detections_hidden"] == 300
    g = {x["detector"]: x for x in s["alert_types"]}
    assert g["tag"]["total"] == 300 and g["tag"]["shown"] == 0 and g["packoff"]["shown"] == 40
    assert s["alert_types"][0]["detector"] == "packoff"            # level tertinggi dulu
    s = alert_section(dets, {"exclude": ["packoff"]}, {})
    assert s["detections_shown"] == 300 and {x["detector"]: x for x in s["alert_types"]}["packoff"]["excluded"]
    assert s["alert_filter"]["exclude_labels"] == [dt.LABELS["packoff"]]


def test_criteria_follow_settings():
    c = {x["detector"]: x for x in dt.criteria({"tag_wob_klb": 8})}
    assert set(c) == set(dt.LABELS) and "8 klb" in c["tag"]["rule"]
    s = alert_section([det(0, "tag", "ADVISORY")], None, {"tag_wob_klb": 8})
    assert [x["detector"] for x in s["alert_criteria"]] == ["tag"] and "8 klb" in s["alert_criteria"][0]["rule"]
