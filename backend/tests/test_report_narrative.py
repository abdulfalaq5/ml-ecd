"""Klien 19 Des: narasi laporan mengikuti bahasa tampilan dan kategori akurasi uji ECD."""
from app.reports import report as rp


def test_accuracy_grade_thresholds():
    assert rp.accuracy_grade({"mae": 0.18, "within_tol_pct": 78.2, "bias": 0.047}) == {"grade": "good", "bias_flag": False}
    assert rp.accuracy_grade({"mae": 0.594, "within_tol_pct": 5.1, "bias": -0.589}) == {"grade": "poor", "bias_flag": True}
    assert rp.accuracy_grade({"mae": 0.35, "within_tol_pct": 30, "bias": 0.1})["grade"] == "fair"
    assert rp.accuracy_grade({"mae": 0.15, "within_tol_pct": 60, "bias": 0})["grade"] == "fair"
    assert rp.accuracy_grade({}) is None


def _ecd_test(lang):
    m = {"model": {"r2": -3.775, "mae": 0.594, "rmse": 0.638, "bias": -0.589, "within_tol_pct": 5.1, "slope": 1.2, "intercept": -1.5},
         "live": {"r2": -1.3, "mae": 0.18, "rmse": 0.44, "bias": 0.047, "within_tol_pct": 78.2, "slope": 0.16, "intercept": 8.4}}
    return {"kind": "ecd_test", "well": "BEKA 0259", "period": ["2026-12-17T05:30:00+00:00", "2026-12-17T18:00:00+00:00"],
            "n_points": 1272, "metrics": m, "y_range": [8.91, 10.67], "y_std": 0.292, "tol": 0.2, "lang": lang}


def test_ecd_test_narrative_languages_and_grade():
    idn = rp.template_narrative(_ecd_test("id"))
    en = rp.template_narrative(_ecd_test("en"))
    assert "Akurasi: Perlu perhatian; prediksi konsisten lebih rendah" in idn and "Akurasi: Baik." in idn
    assert "Accuracy: Needs attention; prediction consistently low" in en and "Accuracy: Good." in en
    assert "Uji ECD" not in en and "titik" not in en


def test_daily_narrative_english():
    s = {"kind": "daily", "well": "BEKA 0259", "period": ["2026-12-18T20:26:13+00:00", "2026-12-18T21:26:13+00:00"], "data_minutes": 60,
         "ecd_mean": None, "ecd_max": None, "ecd_source": "prediksi ⓥ", "ppfg": "Rec 03 v1 (approved)", "level_minutes": {"WARNING": 60},
         "detections": [{"detector": "static_mw", "label": "MW statis < batas bawah (pumps off)"}], "alert_filter": {}, "model": "ecd-rf v10 (shadow)", "lang": "en"}
    txt = rp.template_narrative(s)
    assert txt.startswith("Well BEKA 0259, period") and "Static MW < lower bound (pumps off) (1)" in txt and "Sumur" not in txt
