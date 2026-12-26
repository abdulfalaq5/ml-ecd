"""Uji logika ML & alert dengan data sintetis (tanpa database)."""
import numpy as np
import pandas as pd
import pytest

from app.core.alerts import DEFAULT_THRESHOLDS, classify
from app.core.features import FEATURES
from app.ml.pipeline import MWOnly, TreeModel, labeled, metrics, persistence


def synth(n=3000, mw=(9.0, 9.6), seed=0, well="W"):
    """ECD = MW + APL(flow, tvd) + noise: pola fisik sederhana yang harus bisa dipelajari lintas sumur."""
    r = np.random.default_rng(seed)
    idx = pd.date_range("2026-11-01", periods=n, freq="30s", tz="UTC")
    d = pd.DataFrame(index=idx)
    d["mw"] = r.uniform(*mw, n)
    d["flow_in"] = r.uniform(300, 900, n)
    d["tvd_bit"] = r.uniform(1000, 6000, n)
    d["bit_depth"] = d["tvd_bit"] * 1.05
    d["hole_depth"] = d["bit_depth"] + r.uniform(0, 30, n)
    d["spp"] = 0.002 * d["flow_in"] ** 2 + 0.05 * d["tvd_bit"]
    for c in ("rpm", "wob", "rop", "hookload", "torque", "off_bottom", "block_vel", "t_pumps_on", "inc_bit"):
        d[c] = r.uniform(0, 1, n)
    d["ecd"] = d["mw"] + 0.0006 * d["flow_in"] + 0.00002 * d["tvd_bit"] + r.normal(0, 0.02, n)
    d["hole_size"] = 8.5
    d["state"] = "DRILL_ROT"
    d["well"] = well
    return d


def test_features_are_surface_only():
    """ECD/ANP/PWD tidak boleh menjadi fitur (konfigurasi surface-only, proposal Bab 5.5)."""
    assert not {"ecd", "anp", "ecd_pred", "pwd"} & set(FEATURES)


@pytest.mark.parametrize("algo", ["rf", "xgb", "lgbm"])
def test_tree_extrapolates_to_unseen_mw(algo):
    """Target ΔECD: sumur dengan MW di luar rentang training tetap terprediksi (pohon tidak bisa ekstrapolasi
    ECD absolut). Dengan target ECD langsung, error ≈ selisih MW (~1 ppg)."""
    tr, te = synth(mw=(9.0, 9.6)), synth(mw=(10.4, 10.8), seed=1)
    m = TreeModel(algo).fit(tr[FEATURES], tr["ecd"])
    mae = np.abs(m.predict(te[FEATURES]) - te["ecd"]).mean()
    assert mae < 0.1, mae


def test_missing_mw_gives_no_prediction():
    tr = synth()
    te = synth(n=50, seed=2)
    te.loc[te.index[:10], "mw"] = np.nan
    for m in (TreeModel("lgbm").fit(tr[FEATURES], tr["ecd"]), MWOnly().fit(tr[FEATURES], tr["ecd"])):
        p = m.predict(te[FEATURES])
        assert np.isnan(p[:10]).all() and np.isfinite(p[10:]).all()


def test_labeled_filters():
    d = synth(n=100)
    d.loc[d.index[0], "state"] = "STATIC"          # pompa mati
    d.loc[d.index[1], "mw"] = np.nan               # tanpa MW
    d.loc[d.index[2], "ecd"] = 25.0                # ECD tidak fisik
    d.loc[d.index[3], "bit_depth"] = 105888.0      # glitch bit depth
    d.loc[d.index[4], "flow_in"] = np.nan
    d.loc[d.index[5], "ecd"] = d.loc[d.index[5], "mw"] - 0.5   # ECD < MW saat pompa hidup (loss): bukan label
    lab = labeled(d)
    assert len(lab) == 94 and not set(d.index[:6]) & set(lab.index)
    assert len(labeled(d, need_mw=False)) == 96


def test_tree_prediction_never_below_mw_when_pumping():
    """Keluhan klien 27 Nov: saat loss ECD ⓥ di bawah MW. Rugi gesek annulus ≥ 0, jadi ECD ⓥ ≥ MW."""
    tr = synth()
    tr.loc[tr.index[:1500], "ecd"] = tr["mw"][:1500] - 0.6        # label buruk (loss) yang lolos ke training
    m = TreeModel("rf").fit(tr[FEATURES], tr["ecd"])
    te = synth(seed=3)
    assert (m.predict(te[FEATURES]) >= te["mw"].to_numpy() - 1e-9).all()


def test_persistence_ignores_gaps():
    d = synth(n=10)
    d.index = d.index[:5].append(d.index[5:] + pd.Timedelta(hours=2))  # gap 2 jam
    m = persistence(d, 30)
    assert m["n"] == 8  # 9 pasangan - 1 pasangan melintasi gap


def test_metrics_basic():
    m = metrics(np.array([10.0, 10.2]), np.array([10.1, 10.2]))
    assert m["n"] == 2 and abs(m["mae"] - 0.05) < 1e-9 and m["within_tol"] == 1.0


def _frame(n=20):
    idx = pd.date_range("2026-11-01", periods=n, freq="30s", tz="UTC")
    return pd.DataFrame({"ecd": np.nan, "ecd_pred": np.nan, "mw": 9.5, "state": "DRILL_ROT",
                         "margin_up_bit": np.nan, "margin_up_oh": np.nan, "fg_bit": np.nan, "fg_oh": np.nan,
                         "lower_bit": np.nan}, index=idx)


def test_unavailable_when_pumping_without_ecd_reference():
    d = _frame()
    d.loc[d.index[:5], "state"] = "STATIC"
    out = classify(d, DEFAULT_THRESHOLDS)
    assert (out["level"].iloc[5:] == "UNAVAILABLE").all()
    assert (out["level"].iloc[:5] == "NORMAL").all()  # pompa mati: ECD tidak relevan


def test_detection_overrides_unavailable():
    d = _frame()
    det = [{"start": d.index[3].isoformat(), "end": d.index[6].isoformat(), "level": "ADVISORY", "label": "uji"}]
    out = classify(d, DEFAULT_THRESHOLDS, det)
    assert out["level"].iloc[4] == "ADVISORY"


def test_margin_levels():
    d = _frame()
    d["ecd_pred"] = 10.0
    d["margin_up_bit"] = 0.0
    d["fg_bit"] = np.r_[np.full(10, 10.6), np.full(10, 9.9)]   # margin 0.6 -> NORMAL, -0.1 -> CRITICAL
    d["fg_oh"] = d["fg_bit"]
    d["lower_bit"] = 8.0
    out = classify(d, DEFAULT_THRESHOLDS)
    assert out["level"].iloc[2] == "NORMAL" and out["level"].iloc[-1] == "CRITICAL"


def _rig(n=400, fo=2.0):
    idx = pd.date_range("2026-11-01", periods=n, freq="30s", tz="UTC")
    d = pd.DataFrame({"state": "DRILL_ROT", "flow_in": 600.0, "spp": 1500.0, "torque": 5.0, "rpm": 60.0,
                      "hookload": 150.0, "wob": 10.0, "block_vel": 0.0, "off_bottom": 0.0, "bit_depth": 5000.0,
                      "flow_out_pct": fo, "active_pit": 500.0}, index=idx)
    return d


def test_loss_ignores_noisy_low_flowout():
    from app.anomaly import detectors
    d = _rig(fo=2.0)
    d.loc[d.index[300:], "flow_out_pct"] = 1.0  # 2 % -> 1 %: noise paddle, bukan loss
    assert not [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]


def test_loss_single_vs_corroborated():
    from app.anomaly import detectors
    d = _rig(fo=40.0)
    d.loc[d.index[300:], "flow_out_pct"] = 25.0
    one = [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]
    assert one and max(x["level"] for x in one) == "ADVISORY"
    d.loc[d.index[300:], "active_pit"] = np.linspace(500, 460, 100)  # 8 bbl / 10 mnt
    two = [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]
    assert any(x["level"] == "WARNING" for x in two)


def test_loss_corroborated_by_ecd_below_mw():
    """Flow out turun + ECD terukur jatuh di bawah MW (kolom lumpur turun) = WARNING; ECD < MW saja bukan alarm."""
    from app.anomaly import detectors
    d = _rig(fo=40.0).assign(mw=10.0, ecd=10.4)
    d.loc[d.index[300:], "ecd"] = 9.7
    assert not [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]
    d.loc[d.index[300:], "flow_out_pct"] = 25.0
    hit = [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]
    assert any(x["level"] == "WARNING" for x in hit)


def test_detectors_survive_coarse_buckets():
    """Bucket kasar (mis. 7 menit) tidak boleh membuat rolling crash (bug tampilan 7 hari)."""
    from app.anomaly import detectors
    d = _rig(n=60)
    d.index = pd.date_range("2026-11-01", periods=60, freq="420s", tz="UTC")
    d["ecd_pred"] = 10.0
    d["ecd"] = np.nan
    d["t_pumps_on"] = 60.0
    d["mw"] = 9.5
    detectors.run(d)


def test_loss_note_without_pwd_and_below_mw():
    """Loss tanpa PWD diberi catatan 'tekanan nyata bisa < ECD ⓥ'; dengan PWD & ECD < MW: catatan margin ke PP."""
    from app.anomaly import detectors
    from app.core.alerts import classify
    d = _rig(fo=40.0).assign(mw=10.0, margin_static=1.2, lower_bit=8.8)
    d.loc[d.index[300:], "flow_out_pct"] = 25.0
    loss = [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]
    assert loss and loss[0]["no_pwd"] and "Tanpa ECD terukur" in loss[0]["note"] and loss[0]["overbalance_static"] == 1.2
    out = classify(d.assign(ecd_pred=10.4), DEFAULT_THRESHOLDS, loss)
    assert out["reason"].str.contains("tanpa PWD").any()
    d = d.assign(ecd=10.4)
    d.loc[d.index[300:], "ecd"] = 9.6
    loss = [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]
    assert not loss[0]["no_pwd"] and "di bawah MW" in loss[0]["note"] and "0.80" in loss[0]["note"]


def test_loss_ignores_pit_spikes_and_drilled_volume():
    """Klien 25 Des (BEKA 0259): dip pit sesaat 1–2 sampel (418 → 375 bbl, pulih) memicu ±90 'loss' semalam; pemakaian lumpur
    untuk mengisi lubang yang dibor juga bukan loss. Penurunan pit yang menetap tetap terdeteksi."""
    from app.anomaly import detectors
    d = _rig(fo=40.0)
    for i in range(250, 400, 17):                                   # dip sesaat, pulih sampel berikutnya
        d.iloc[i, d.columns.get_loc("active_pit")] = 375.0
    assert not [x for x in detectors.run(d)["detections"] if x["detector"] == "loss"]
    dr = _rig(fo=40.0).assign(hole_depth=np.linspace(5000, 5200, 400), hole_size=12.25)   # 200 ft dalam 200 mnt
    dr["active_pit"] = 500.0 - (dr["hole_depth"] - 5000) * 12.25 ** 2 / 1029.4        # pit turun sebesar volume lubang
    assert not [x for x in detectors.run(dr)["detections"] if x["detector"] == "loss"]
    real = _rig(fo=40.0)
    real.loc[real.index[300:], "active_pit"] = np.linspace(500, 460, 100)              # 4 bbl / 5 mnt, menetap
    assert [x for x in detectors.run(real)["detections"] if x["detector"] == "loss"]


def test_motor_stall_separate_from_packoff():
    """Klien 25 Des (BEKA 0259): lonjakan SPP mendadak saat sliding di dasar + WOB jatuh = motor stall, bukan pack-off.
    ≥ 3 stall dalam 60 mnt = WARNING. SPP naik bertahap tanpa WOB jatuh tetap pack-off."""
    from app.anomaly import detectors
    d = _rig(fo=40.0).assign(state="SLIDE", rpm=0.0, wob=7.0, t_pumps_on=99.0)
    for i in (200, 240, 280):                                   # 3 stall @ 30 s: SPP +300 psi, WOB jatuh, 1 mnt
        d.iloc[i:i + 2, d.columns.get_loc("spp")] = 1850.0
        d.iloc[i:i + 2, d.columns.get_loc("wob")] = 1.5
    det = detectors.run(d)["detections"]
    st = [x for x in det if x["detector"] == "motor_stall"]
    assert len(st) == 3 and st[-1]["level"] == "WARNING" and st[0]["level"] == "ADVISORY"
    assert not [x for x in det if x["detector"] == "packoff"]
    assert any(f["k"] == "wob" and f["v"] == 1.5 for f in st[0]["facts"])
    assert st[-1]["repeat"]["n_depth"] == 2
    po = _rig(fo=40.0).assign(t_pumps_on=99.0)
    po.loc[po.index[300:], "spp"] = 2000.0                      # naik dan bertahan, WOB tetap → bukan stall
    det = detectors.run(po)["detections"]
    assert not [x for x in det if x["detector"] == "motor_stall"]


def test_stall_pattern_below_threshold_is_not_packoff():
    """Klien 25 Des: stall = spike > 300 psi. Lonjakan +200 psi dengan WOB jatuh di dasar tidak di-alert stall, tapi juga bukan pack-off."""
    from app.anomaly import detectors
    d = _rig(fo=40.0).assign(state="SLIDE", rpm=0.0, wob=7.0, t_pumps_on=99.0)
    d.iloc[200:206, d.columns.get_loc("spp")] = 1900.0          # +400 psi selama 3 mnt → stall
    d.iloc[200:206, d.columns.get_loc("wob")] = 1.0
    d.iloc[300:304, d.columns.get_loc("spp")] = 1720.0          # +220 psi, WOB jatuh → bukan stall, bukan pack-off
    d.iloc[300:304, d.columns.get_loc("wob")] = 1.0
    det = detectors.run(d, {"spp_rise_psi": 150, "spp_rise_pct": 5})["detections"]
    assert [x["start"] for x in det if x["detector"] == "motor_stall"] == [d.index[200].isoformat()]
    assert not [x for x in det if x["detector"] == "packoff"]


def test_hanging_while_sliding_detected_without_spp_spike():
    """Klien 27 Des (BEKA 0259): slide di dasar, WOB permukaan tinggi, lubang hampir tidak maju, SPP turun saat WOB naik →
    hanging (weight transfer), walau tanpa lonjakan SPP. Slide yang maju normal / WOB rendah tidak di-alert."""
    from app.anomaly import detectors

    def well(slide_rate, slide_wob):
        d = _rig(n=600, fo=40.0).assign(t_pumps_on=99.0, rop=50.0)
        hole = np.empty(600)
        hole[:120] = 3200 + np.arange(120) * 50 / 120             # 1 jam rotate 50 ft/jam
        hole[120:] = hole[119] + np.arange(1, 481) * slide_rate / 120
        d["hole_depth"] = hole
        d["bit_depth"] = hole
        s = d.index[120:]
        saw = slide_wob + 8 * np.sin(np.arange(480) / 6)          # WOB menumpuk lalu lepas
        d.loc[s, "state"], d.loc[s, "rpm"], d.loc[s, "wob"] = "CIRC", 0.0, saw
        d.loc[s, "spp"] = 1750 - 5 * (saw - slide_wob)            # SPP turun saat WOB naik
        d.loc[s, "rop"] = slide_rate
        return d
    det = detectors.run(well(4.0, 25.0))["detections"]
    h = [x for x in det if x["detector"] == "hanging"]
    assert len(h) == 1 and h[0]["level"] == "WARNING"
    assert pd.Timestamp(h[0]["start"]) >= well(4.0, 25.0).index[120 + 40]   # butuh ≥ 70% dari jendela 30 mnt slide
    k = {f["k"]: f for f in h[0]["facts"]}
    assert k["wob_slide"]["v"] > 20 and k["hole_rate"]["exp"] == 50 and k["hole_rate"]["v"] < 10
    assert k["spp_per_wob"]["v"] < 0
    assert not [x for x in detectors.run(well(30.0, 25.0))["detections"] if x["detector"] == "hanging"]   # slide maju normal
    assert not [x for x in detectors.run(well(4.0, 8.0))["detections"] if x["detector"] == "hanging"]     # WOB rendah
    adv = [x for x in detectors.run(well(4.0, 25.0), {"hang_rot_ratio": 0.0, "hang_warn_h": 6})["detections"] if x["detector"] == "hanging"]
    assert adv and adv[0]["level"] == "ADVISORY"
