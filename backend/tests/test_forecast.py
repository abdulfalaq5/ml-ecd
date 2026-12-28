"""Uji ramalan ECD berbasis rencana (app/core/forecast.py) dan penanda ECD beku (features.stale_ecd_mask)."""
import numpy as np
import pandas as pd
import pytest

from app.core import forecast as fc
from app.core.features import add_features, stale_ecd_mask

MW = 10.0


def fake_predict(X: pd.DataFrame) -> np.ndarray:
    """'Model' ECD ⓥ sederhana: MW + 0,4 + sedikit naik dengan kedalaman."""
    return X["mw"].to_numpy() + 0.4 + 2e-5 * X["bit_depth"].to_numpy()


def rig_frame(hours: float = 3.0, start_md: float = 5000.0, rop: float = 60.0, conn_every_min: int = 60,
              offset: float = 0.1) -> pd.DataFrame:
    """Data bor sintetis: pompa 600 gpm, RPM 120, WOB 20, ROP 60 ft/jam, sambung pipa 5 menit tiap jam.
    ECD terukur = fake_predict + `offset`; saat & ±5 menit setelah pompa mati nilainya beku (ditahan)."""
    idx = pd.date_range("2026-11-01", periods=int(hours * 120), freq="30s", tz="UTC")
    n = len(idx)
    minute = np.arange(n) / 2
    off = (minute % conn_every_min) >= conn_every_min - 5
    hole = start_md + np.cumsum(np.where(off, 0, rop / 120))
    df = pd.DataFrame({"flow_in": np.where(off, 0.0, 600.0), "spp": np.where(off, 0.0, 2500.0),
                       "rpm": np.where(off, 0.0, 120.0), "wob": np.where(off, 0.0, 20.0), "rop": np.where(off, 0.0, rop),
                       "hookload": 150.0, "torque": np.where(off, 0.0, 10.0), "bit_depth": hole, "hole_depth": hole}, index=idx)
    ecd = MW + 0.4 + 2e-5 * hole + offset
    held = pd.Series(np.where(off, np.nan, ecd), index=idx)
    after = pd.Series(off, index=idx).shift(10, fill_value=False) & ~off       # 5 menit setelah pompa hidup: masih beku
    held[after] = np.nan
    df["ecd"] = held.ffill()
    mw = pd.DataFrame({"md": [0.0], "mw": [MW]})
    sv = pd.DataFrame({"md": [0.0, 20000.0], "tvd": [0.0, 20000.0], "inc": [0.0, 0.0], "azi": [0.0, 0.0], "dls": [0.0, 0.0]})
    return add_features(df, mw, sv)


SURVEY = pd.DataFrame({"md": [0.0, 20000.0], "tvd": [0.0, 20000.0], "inc": [0.0, 0.0]})


def test_stale_mask_marks_frozen_value_after_pump_restart():
    idx = pd.date_range("2026-11-01", periods=8, freq="30s", tz="UTC")
    df = pd.DataFrame({"flow_in": [600, 600, 0, 0, 600, 600, 600, 600],
                       "ecd": [10.5, 10.6, 10.6, 10.6, 10.6, 10.6, 10.8, 10.8]}, index=idx)
    assert list(stale_ecd_mask(df)) == [False, False, True, True, True, True, False, False]
    df.loc[idx[2], "flow_in"] = np.nan                         # flow kosong ≠ pompa mati
    df.loc[idx[3], "flow_in"] = np.nan
    assert not stale_ecd_mask(df).any()


def test_reference_uses_only_fresh_ecd_and_finds_bias():
    hist = rig_frame()
    ref = fc.reference(hist, fake_predict)
    fresh = (~hist["ecd_stale"]) & (hist["flow_in"] > 50) & (hist.index >= hist.index[-1] - pd.Timedelta(minutes=60))
    assert ref.n_calib == int(fresh.sum())
    assert ref.bias == pytest.approx(0.1, abs=1e-6)
    assert ref.flow == 600 and ref.rpm == 120 and ref.wob == 20 and ref.rop == pytest.approx(60)


def test_unchanged_plan_continues_measured_ecd():
    hist = rig_frame()
    res = fc.forecast(hist, [{"op": "drill", "hours": 2}], fake_predict, SURVEY, connections=False, both=False)
    tl = res["timeline"]
    last_true = MW + 0.4 + 2e-5 * hist["hole_depth"].iloc[-1] + 0.1
    assert tl["ecd"].iloc[0] == pytest.approx(last_true, abs=0.01)
    assert tl["hole_depth"].iloc[-1] == pytest.approx(hist["hole_depth"].iloc[-1] + 120, abs=1)   # 2 jam × 60 ft/jam


@pytest.mark.parametrize("change", [{"flow": 720}, {"rpm": 180}, {"wob": 30}])
def test_controls_move_ecd_in_physical_direction(change):
    hist = rig_frame()
    base = fc.forecast(hist, [{"op": "drill", "hours": 2}], fake_predict, SURVEY, connections=False, both=False)["timeline"]
    up = fc.forecast(hist, [{"op": "drill", "hours": 2, **change}], fake_predict, SURVEY, connections=False, both=False)["timeline"]
    down = fc.forecast(hist, [{"op": "drill", "hours": 2, **{k: v * 0.5 for k, v in change.items()}}], fake_predict, SURVEY,
                       connections=False, both=False)["timeline"]
    assert up["ecd"].iloc[-1] > base["ecd"].iloc[-1] > down["ecd"].iloc[-1]


def test_flow_response_follows_power_law():
    hist = rig_frame()
    ref = fc.reference(hist, fake_predict)
    off = {}                                    # tanpa PV/YP → hidraulika tidak aktif: APL × (Q/Q0)^0,6
    base = fc.forecast(hist, [{"op": "circ", "hours": 1}], fake_predict, SURVEY, cfg=off, connections=False, both=False, ref=ref)["timeline"]
    hi = fc.forecast(hist, [{"op": "circ", "hours": 1, "flow": 1200}], fake_predict, SURVEY, cfg=off, connections=False, both=False, ref=ref)["timeline"]
    apl = base["apl_ref"].iloc[0]
    # sirkulasi tanpa bor: cutting dari acuan terangkat bertahap, jadi bandingkan komponen flow saja
    assert hi["d_flow"].iloc[0] == pytest.approx(apl * (2 ** 0.6 - 1), rel=1e-6)


def test_connections_drop_to_static_and_take_time():
    hist = rig_frame()
    start = hist["hole_depth"].iloc[-1]
    plan = [{"op": "drill", "to_md": start + 620, "rop": 62}]
    res = fc.forecast(hist, plan, fake_predict, SURVEY, cfg={"every_ft": 62, "off_min": 5}, connections=True, both=True)
    tl, cont = res["timeline"], res["continuous"]
    off = tl[tl["op"] == "sambung"]
    assert res["summary"]["connections"] == 9                  # tidak ada sambungan di target akhir
    assert (off["ecd"] == off["mw"]).all() and (~off["pumps"]).all()
    assert off.groupby((off.index.to_series().diff() != pd.Timedelta("30s")).cumsum())["hole_depth"].nunique().max() == 1
    assert res["summary_continuous"]["connections"] == 0
    assert (tl.index[-1] - cont.index[-1]) == pd.Timedelta(minutes=45)        # 9 × 5 menit


def test_target_and_hours_sets_rop_including_connections():
    hist = rig_frame()
    start = hist["hole_depth"].iloc[-1]
    res = fc.forecast(hist, [{"op": "drill", "to_md": start + 310, "hours": 6}], fake_predict, SURVEY,
                      cfg={"every_ft": 62, "off_min": 6}, connections=True, both=False)
    tl = res["timeline"]
    assert tl["hole_depth"].iloc[-1] == pytest.approx(start + 310, abs=1)
    first_hit = tl.index[tl["hole_depth"] >= start + 310 - 1e-6][0]
    assert (tl.index[-1] - first_hit) <= pd.Timedelta(minutes=1)              # tiba tepat di akhir 6 jam
    assert not [w for w in res["warnings"] if not w.startswith(("PV/YP", "Hidraulika tidak aktif"))]


def test_margin_alert_ahead_when_fg_drops_with_depth():
    hist = rig_frame()
    start = hist["hole_depth"].iloc[-1]
    ppfg = pd.DataFrame({"md": [0, start, start + 200, 20000], "tvd": [0, start, start + 200, 20000],
                         "pp": [8.6] * 4, "sfg": [np.nan] * 4, "fg_min": [12.0, 12.0, 10.7, 10.7], "fg_max": [np.nan] * 4})
    res = fc.forecast(hist, [{"op": "drill", "hours": 6}], fake_predict, SURVEY, ppfg=ppfg, shoe_md=start - 50, both=False)
    s = res["summary"]
    assert "WARNING" in s["first"] and s["first"]["WARNING"]["md"] > start
    assert s["margin_min"]["kind"] == "FG (loss)" and s["margin_min"]["margin"] < 0.25


def test_backtest_beats_persistence_on_trend():
    frame = rig_frame(hours=8)
    t_cut = frame.index[0] + pd.Timedelta(hours=3)
    bt = fc.backtest(frame, t_cut, 4, fake_predict, SURVEY)
    m = bt["metrics"]
    assert m["n"] > 100 and m["mae"] < 0.02
    assert {"mae_persist", "max_err", "max_err_persist"} <= set(m)
    assert bt["forecast"]["timeline"]["op"].eq("sambung").any()


def test_invalid_plans_raise():
    hist = rig_frame()
    with pytest.raises(ValueError):
        fc.forecast(hist, [{"op": "drill"}], fake_predict, SURVEY)
    with pytest.raises(ValueError):
        fc.forecast(hist, [{"op": "drill", "to_md": 100, "hours": 1}], fake_predict, SURVEY)
    with pytest.raises(ValueError):
        fc.forecast(hist, [{"op": "drill", "to_md": hist["hole_depth"].iloc[-1] + 5000, "hours": 1}], fake_predict, SURVEY)
    with pytest.raises(ValueError):
        fc.forecast(hist, [{"op": "terbang", "hours": 1}], fake_predict, SURVEY)


def test_hydraulic_flow_response_and_hyd_base():
    hist = rig_frame()
    ref = fc.reference(hist, fake_predict)
    cfg = {"pv": 20, "yp": 18, "hole_size": 8.5, "base": "ml"}
    plan = lambda q: [{"op": "circ", "hours": 1, "flow": q}]
    base = fc.forecast(hist, plan(600), fake_predict, SURVEY, cfg=cfg, connections=False, both=False, ref=ref)
    hi = fc.forecast(hist, plan(720), fake_predict, SURVEY, cfg=cfg, connections=False, both=False, ref=ref)
    b, h = base["timeline"], hi["timeline"]
    assert h["d_flow"].iloc[0] == pytest.approx(b["apl_ref"].iloc[0] * (h["apl_hyd"].iloc[0] / b["apl_hyd"].iloc[0] - 1), rel=1e-6)
    assert h["d_flow"].iloc[0] > 0 and base["hydraulics"]["default_rheo"] is False and any(c["od"] == 7.0 for c in base["hydraulics"]["string"])
    # dasar hidraulika: di jam mulai sama dengan ECD terukur (kalibrasi c), lalu naik dengan kedalaman bor
    hyd = fc.forecast(hist, [{"op": "drill", "hours": 2}], fake_predict, SURVEY, cfg={**cfg, "base": "hyd"}, connections=False, both=False, ref=ref)
    t = hyd["timeline"]
    assert hyd["hydraulics"]["base"] == "hyd"
    assert t["ecd"].iloc[0] == pytest.approx(MW + ref.apl, abs=0.01)
    assert hyd["hydraulics"]["c"] > 0


def test_report_tables_hourly_and_regression():
    hist = rig_frame()
    r = fc.forecast(hist, [{"op": "drill", "hours": 2.5}], fake_predict, SURVEY, None, None, None, {})
    h = fc.hourly_table(r["timeline"])
    assert [x["jam_ke"] for x in h] == [1, 2, 3] and h[-1]["md_akhir"] == round(r["summary"]["md_end"])
    assert max(x["ecd_maks"] for x in h) == r["summary"]["ecd_circ_max"]["ecd"] and h[0]["margin_min"] is None
    p = pd.Series(np.linspace(10, 11, 2000))
    g = fc.regression(p * 0.5 + 5, p)
    assert g["slope"] == 0.5 and g["intercept"] == 5 and g["r2_corr"] == 1 and g["r2"] < 1 and len(g["scatter"]) <= 800
    assert fc.regression(p[:5], p[:5]) is None


def test_window_table_band_and_profile():
    """Angka awal → akhir format klien 10 Des: tekanan memakai TVD, margin konsisten, pita P10–P90 melebar."""
    ppfg = pd.DataFrame({"md": [0.0, 3000.0, 20000.0], "pp": [8.5, 8.6, 8.8], "sfg": [8.4, 9.2, 9.4], "fg_min": [13.0, 13.5, 14.0], "fg_max": [14.0, 14.5, 15.0]})
    r = fc.forecast(rig_frame(), [{"op": "drill", "hours": 4}], fake_predict, SURVEY, ppfg, 1000.0, None, {})
    tl, w = r["timeline"], fc.window_table(r["timeline"], ppfg)
    b = w["end"]
    assert abs(b["hydrostatic_psi"] + b["apl_psi"] - b["bhcp_psi"]) <= 1.5 and b["tvd"] <= b["md"]
    assert abs(b["bhcp_psi"] - 0.052 * b["ecd"] * b["tvd"]) < 0.052 * 0.006 * b["tvd"] + 1
    assert abs(b["m_fg"] - (b["fg"] - b["ecd"])) < 0.011 and abs(b["m_sfg"] - (b["ecd"] - b["sfg"])) < 0.011
    assert (tl["ecd_p10"] <= tl["ecd_circ_all"] + 1e-9).all() and (tl["ecd_p90"] > tl["ecd_circ_all"]).all()
    assert (tl["ecd_p10"] >= np.minimum(tl["mw"], tl["ecd_circ_all"]) - 1e-9).all()
    wd = tl["ecd_p90"] - tl["ecd_circ_all"]
    assert wd.iloc[-1] > wd.iloc[0]
    p = fc.window_profile(ppfg, 1000.0, tl)
    assert p["md"][0] == 1000.0 and p["md"][-1] > b["md"] and len(p["fg_min"]) == len(p["md"])
    assert fc.window_profile(None, None, tl) is None


def test_margin_inside_casing_uses_open_hole_only():
    """GW339 12 Des: bit 1.884 ft, shoe 5.354 ft. Batas formasi di kedalaman bit tertutup casing: tidak dipakai."""
    h = rig_frame()
    md = float(h["bit_depth"].iloc[-1])
    ppfg = pd.DataFrame({"md": [0.0, md + 100, md + 101, md + 2000], "pp": [8.5, 8.5, 8.6, 8.6], "sfg": [12.0, 12.0, 9.0, 9.0], "fg_min": [9.5, 9.5, 14.0, 14.0]})
    h["hole_depth"] = h["hole_reached"] = md + 1000
    r = fc.forecast(h, [{"op": "circ", "hours": 1}], fake_predict, SURVEY, ppfg, md + 500, None, {})
    tl, w = r["timeline"], fc.window_table(r["timeline"], ppfg, md + 500)
    assert tl["in_casing"].all() and w["in_casing"] and w["end"]["sfg"] is None and w["end"]["fg"] == 14.0
    assert abs(w["end"]["m_static"] - (w["end"]["mw"] - 9.0)) < 0.011
    assert r["summary"]["margin_min"]["kind"] in ("statis vs PP/SFG", "FG (loss)")


def test_shoe_deeper_than_hole_does_not_hide_bit_margin():
    """Hitung mundur di section awal: shoe yang tercatat belum terpasang, batas di bit tetap berlaku."""
    h = rig_frame()
    ppfg = pd.DataFrame({"md": [0.0, 20000.0], "pp": [8.5, 8.5], "sfg": [9.0, 9.0], "fg_min": [14.0, 14.0]})
    tl = fc.forecast(h, [{"op": "circ", "hours": 1}], fake_predict, SURVEY, ppfg, 9000.0, None, {})["timeline"]
    assert not tl["in_casing"].any() and tl["fg_bit"].notna().all()


def test_after_target_reached_is_circulation_and_td_time_reported():
    """Klien 17 Des (BEKA 0259): bor ke target lalu sisa jam masih berlabel Drill; TD tercapai harus terpisah dari akhir rencana."""
    hist = rig_frame()
    start = hist["hole_depth"].iloc[-1]
    res = fc.forecast(hist, [{"op": "drill", "to_md": start + 100, "hours": 3, "rop": 100}], fake_predict, SURVEY,
                      connections=False, both=False)
    tl, s = res["timeline"], res["summary"]
    hit = tl.index[tl["rop"] > 0][-1]                                           # langkah bor terakhir = tiba di target
    assert tl.at[hit, "hole_depth"] == pytest.approx(start + 100, abs=1e-6)
    assert set(tl.loc[tl.index > hit, "op"]) == {"circ"} and (tl.loc[tl.index > hit, "rop"] == 0).all()
    assert s["td"]["md"] == pytest.approx(start + 100, abs=1) and pd.Timestamp(s["td"]["time"]) == hit
    assert s["td"]["hours"] == pytest.approx(1.0, abs=0.05) and s["hours"] == pytest.approx(3.0, abs=0.01)


def test_static_margin_follows_bit_md():
    """Klien 25 Des: "margin SFG mengikuti depth MD saja sesuai PPFG … yang maksimum kan sudah lewat" → batas bawah statis di
    kedalaman bit (SFG 9,58 di atas bit tidak dipakai lagi; dulu klien 17 Des: tertinggi open hole). Bit di dalam casing →
    dasar lubang."""
    hist = rig_frame()
    start = hist["hole_depth"].iloc[-1]
    ppfg = pd.DataFrame({"md": [0, start - 300, start - 200, start - 100, 20000], "tvd": [0, start - 300, start - 200, start - 100, 20000],
                         "pp": [8.3] * 5, "sfg": [9.0, 9.0, 9.58, 9.0, 9.55], "fg_min": [13.0] * 5, "fg_max": [np.nan] * 5})
    res = fc.forecast(hist, [{"op": "circ", "hours": 1}], fake_predict, SURVEY, ppfg=ppfg, shoe_md=start - 400, both=False)
    tl = res["timeline"]
    w = fc.window_table(tl, ppfg, start - 400)["end"]
    bit = float(tl["bit_depth"].iloc[-1])
    sfg_bit = float(np.interp(bit, ppfg["md"], ppfg["sfg"]))
    assert sfg_bit < 9.1 and w["lower_oh"] == pytest.approx(sfg_bit, abs=0.01) and w["lower_oh_md"] == pytest.approx(round(bit), abs=1)
    assert w["m_static"] == pytest.approx(w["mw"] - sfg_bit, abs=0.01)
    from app.core.margins import add_margins
    df = pd.DataFrame({"bit_depth": [start - 500.0], "hole_depth": [start], "mw": [9.0], "ecd_pred": [9.0]})
    m = add_margins(df, ppfg, start - 400)                                      # bit di casing → batas di dasar lubang
    assert m["lower_md"].iloc[0] == pytest.approx(float(np.interp(start, ppfg["md"], ppfg["sfg"])), abs=1e-6)


def test_pwd_by_depth_bins_on_bottom_only():
    """Klien 20 Des: ECD terukur per kedalaman sensor (bit − offset), median per 10 ft, hanya bit di dasar & pompa hidup."""
    import numpy as np
    import pandas as pd
    from app.core.forecast import pwd_by_depth
    t = pd.date_range("2026-12-20 03:00", periods=200, freq="30s", tz="UTC")
    bit = np.linspace(600, 799, 200)
    h = pd.DataFrame({"ecd": 9.5 + (np.arange(200) % 2) * 0.2, "bit_depth": bit, "hole_depth": bit, "flow_in": 600.0, "ecd_stale": False}, index=t)
    h.loc[t[-20:], "flow_in"] = 0                  # pompa mati: tidak dipakai
    h.loc[t[:10], "hole_depth"] = 900              # bit jauh dari dasar (tripping): tidak dipakai
    r = pwd_by_depth(h, offset=82, top=504)
    assert r["md"][0] >= 504 + 0 and all(m <= 799 - 82 for m in r["md"])
    assert abs(r["med"][3] - 9.6) < 0.11 and r["p90"][3] >= r["p10"][3]
    assert r["last"]["md"] == round(bit[-21] - 82) and r["offset"] == 82
    assert pwd_by_depth(h, offset=82, top=5000) is None


def test_cuttings_reference_is_time_average_and_ignores_rop_spike():
    """Klien 24 Des (BEKA 0259 07:27): ROP acuan dari satu sampel 30 dtk saat pompa baru naik (ROP 432, flow 265 dari
    703 gpm) membuat cutting acuan semu → rencana ROP 115 meramal ECD turun 0,44 ppg padahal PWD tetap."""
    hist = rig_frame(rop=60.0)
    ref = fc.reference(hist, fake_predict)
    assert ref.rop == pytest.approx(60) and ref.rop_cut == pytest.approx(60)      # bor terus (sambungan = pompa mati)
    half = hist.index >= hist.index[-1] - pd.Timedelta(minutes=30)               # 30 mnt terakhir sirkulasi saja
    h2 = hist.copy()
    h2.loc[half, "rop"] = 0.0
    r2 = fc.reference(h2, fake_predict)
    assert r2.rop == pytest.approx(60) and r2.rop_cut == pytest.approx(60 * 29 / 60, rel=0.15)
    circ = hist.copy()
    circ["rop"] = 0.0
    i = circ.index[-20]
    circ.loc[i, ["rop", "flow_in", "wob"]] = [432.0, 265.0, 64.0]               # satu sampel lonjakan
    r3 = fc.reference(circ, fake_predict)
    assert r3.rop == 0 and r3.rop_cut == 0
    tl = fc.forecast(circ, [{"op": "drill", "hours": 1, "rop": 115}], fake_predict, SURVEY, connections=False, both=False, ref=r3)["timeline"]
    assert tl["d_cut"].min() >= -1e-9 and tl["d_cut"].iloc[-1] > 0                # cutting bertambah, tidak berkurang
    old = fc.reference(circ, fake_predict, {"ref_rop_mode": "orig"})
    assert old.rop == pytest.approx(432) and np.isnan(old.rop_cut)
    assert fc.hold_plan(r2, 4) == [{"op": "drill", "hours": 4, "rop": round(r2.rop_cut, 1)}]
    assert fc.hold_plan(r3, 4) == [{"op": "circ", "hours": 4}] and fc.hold_plan(old, 4)[0]["op"] == "drill"
    assert r3.public()["rop_cut"] == 0 and old.public()["rop_cut"] is None


def test_fg_ahead_and_ecdv_by_depth():
    """Klien 25 Des: FG min di depan bit (BEKA 0259: 10,29 @ 3.088 ft, 212 ft di depan bit 2.876) dan ECD ⓥ per kedalaman."""
    ppfg = pd.DataFrame({"md": [2800, 2876, 2950, 3088, 3500, 4000], "fg_min": [10.74, 10.74, 10.6, 10.29, 10.5, 9.0]})
    a = fc.fg_ahead(ppfg, 2876.0)
    assert a["fg"] == pytest.approx(10.29) and a["md"] == 3088 and a["dist"] == 212 and a["fg_bit"] == pytest.approx(10.74)
    assert fc.fg_ahead(ppfg, 2876.0, look_ft=100)["md"] == 2950 and fc.fg_ahead(ppfg, 4000.0) is None
    t = pd.date_range("2026-12-25", periods=6, freq="30s", tz="UTC")
    h = pd.DataFrame({"ecd_pred": [9.5, 9.6, 9.7, 9.8, 9.9, 9.0], "bit_depth": [2000, 2004, 2012, 2016, 2100, 2200],
                      "hole_depth": [2000, 2004, 2012, 2016, 2100, 2300], "flow_in": [700] * 6}, index=t)
    e = fc.ecdv_by_depth(h, 72.0, 1666.0)
    assert e["md"] == [1925.0, 1935.0, 1945.0, 2025.0] and e["med"][2] == pytest.approx(9.75)            # bit 100 ft di atas dasar diabaikan


def test_lookahead_flags_near_and_touch_fg():
    """Klien 26 Des (ECD forecast seperti geosteering): look-ahead per kedalaman + di mana P90 masuk FG − margin / menyentuh FG."""
    import types
    idx = pd.date_range("2026-12-26", periods=9, freq="30min", tz="UTC")
    tl = pd.DataFrame({"pumps": True, "bit_depth": np.arange(3000, 3090, 10.0), "ecd_circ_all": np.linspace(9.8, 10.2, 9)}, index=idx)
    tl["ecd_p10"] = tl["ecd_circ_all"] - 0.15
    tl["ecd_p90"] = tl["ecd_circ_all"] + 0.2
    tl["fg_bit"] = 10.5
    tl["lower_bit"] = 8.0
    ref = types.SimpleNamespace(t0=idx[0] - pd.Timedelta("30min"), rop=20.0, rop_cut=float("nan"), flow=850.0, rpm=0.0, mw=9.1)
    la = fc.lookahead(tl, ref, margin=0.25)
    assert la["start_md"] == 3000 and la["end_md"] == 3080 and len(la["md"]) == 9
    assert la["near"]["md"] == 3050 and la["near"]["hours"] == 3.0      # P90 10,25 ≥ 10,5 − 0,25
    assert la["touch"] is None and la["below"] is None                  # P90 maks 10,4 < FG 10,5
    t2 = fc.lookahead(tl.assign(fg_bit=10.29), ref, margin=0.25)
    assert t2["touch"]["md"] == 3060 and t2["touch"]["dist_ft"] == 60    # P90 10,30 ≥ FG 10,29 (10,25 belum)
    off = fc.lookahead(tl.assign(pumps=False), ref)
    assert off["empty"]


def test_corridor_max_flow_and_sloughing_scenario():
    """Klien 26 Des (koridor steering): flow maks supaya P90 ≤ FG − 0,15, MW sekarang dan MW + 0,2, dibanding flow minimum."""
    import types
    idx = pd.date_range("2026-12-26", periods=5, freq="1h", tz="UTC")
    calls = []

    def run(q, mw):   # ECD = MW + 0,8 × (q/850)^0,6, P90 = ECD + 0,2; FG 10,29
        calls.append((q, mw))
        e = mw + 0.8 * (q / 850.0) ** 0.6
        return pd.DataFrame({"pumps": True, "bit_depth": np.arange(3088, 3138, 10.0), "ecd_p90": e + 0.2, "fg_bit": 10.29}, index=idx)
    ref = types.SimpleNamespace(flow=850.0, mw=9.1)
    co = fc.corridor(run, ref, margin=0.15, flow_min=400, flow_min_hi=450, mw_step=0.2)
    a, b = co["scenarios"]
    # MW 9,1: P90 ≤ 10,14 → 0,8 (q/850)^0,6 ≤ 0,84 → q ≤ 922 → 900 (grid 25); flow sekarang lolos
    assert a["mw"] == 9.1 and a["max_flow"] == 900 and a["now_ok"] and a["status"] == "ok" and not a["capped"]
    # MW 9,3: ≤ 0,64 → q ≤ 586 → 575; flow sekarang melewati batas
    assert b["mw"] == 9.3 and b["max_flow"] == 575 and not b["now_ok"] and b["now_slack"] < 0 and b["status"] == "ok"
    assert len(calls) < 30                                    # bisection, bukan seluruh grid (2 × 28 titik)
    tight = fc.corridor(run, types.SimpleNamespace(flow=850.0, mw=9.45), margin=0.15)
    assert tight["scenarios"][0]["max_flow"] == 375 and tight["scenarios"][0]["status"] == "sempit"   # q ≤ 375,5 < 450
    assert tight["scenarios"][1]["max_flow"] is None and tight["scenarios"][1]["status"] == "habis"
    assert fc.corridor(run, types.SimpleNamespace(flow=float("nan"), mw=9.1))["empty"]


def test_profile_ecd_merges_time_based_pwd_and_drops_spikes():
    """Klien 26 Des: Profil Depth berhenti di shoe karena file Rec 02 depth tidak di-upload lagi → isi dari Rec 02 waktu
    (kedalaman sensor = bit − offset), file depth tetap diutamakan, spike 12–20 ppg dibuang."""
    from app.core import ecd_profile as ep
    md = np.arange(200.0, 1670.0, 10.0)
    depth = pd.DataFrame({"md": md, "ecd": 10.0})
    depth.loc[[30, 90], "ecd"] = [15.9, 19.9]                  # spike file depth
    keep = ep.despike(depth["md"], depth["ecd"])
    assert not keep.iloc[30] and not keep.iloc[90] and keep.sum() == len(md) - 2
    idx = pd.date_range("2026-12-24", periods=400, freq="1min", tz="UTC")
    bit = np.linspace(1700.0, 3000.0, 400)
    df = pd.DataFrame({"ecd": 9.6, "bit_depth": bit, "hole_reached": bit, "flow_in": 850.0, "sensor_md": bit - 72.0,
                       "mw": np.where(bit < 2400, 8.9, 9.0)}, index=idx)
    df.loc[idx[5], "ecd"] = 12.7                               # spike waktu
    tm = ep.from_time(df)
    assert tm["md"].min() == 1620.0 and tm["md"].max() == 2920.0
    m = ep.merge(depth, tm)
    assert set(m["src"]) == {"d", "t"} and m["ecd"].max() < 11
    assert (m[m["md"] <= 1660]["src"] == "d").all()            # bin yang ada di file depth tidak ditimpa
    assert m["md"].max() == 2920.0 and m["md"].is_monotonic_increasing
    mwd = ep.mw_drilled(df)
    assert mwd["mw"].iloc[0] == 8.9 and mwd["mw"].iloc[-1] == 9.0


def test_corridor_flow_min_by_hole_size():
    """Klien 27 Des: 17-1/2" dan 12-1/4" flow minimum 600 gpm, lubang kecil 400–450; ukuran tak diketahui → lubang kecil."""
    from app.core.alerts import DEFAULT_THRESHOLDS as th
    assert fc.corridor_flow_min(12.25, th) == (600.0, 600.0)
    assert fc.corridor_flow_min(17.5, th) == (600.0, 600.0)
    assert fc.corridor_flow_min(8.5, th) == (400.0, 450.0)
    assert fc.corridor_flow_min(None, th) == (400.0, 450.0)
    assert fc.corridor_flow_min(8.5, {**th, "steer_big_hole_in": 8.0, "steer_flow_min_big": 550}) == (550.0, 550.0)


def test_weak_open_hole_point_uses_ecd_at_its_depth():
    """Klien 28 Des (BEKA 0259): FG min 10,88 di bit 3.808 ft, sand R 10,29 di 3.100–3.234 ft (open hole). Ramalan dulu
    membandingkan ECD bit 10,33 dengan 10,29 (margin −0,04 "di 3.808 ft"). Titik terlemah dibandingkan dengan ECD di
    kedalamannya sendiri; FG bit dan titik terlemah dilaporkan terpisah."""
    from app.core.margins import add_margins, ecd_at_depth, oh_factor
    md = np.array([1700.0, 3099.0, 3100.0, 3234.0, 3235.0, 5000.0])
    ppfg = pd.DataFrame({"md": md, "tvd": md * 0.8, "pp": 8.0, "sfg": 7.0, "fg_min": [10.9, 10.88, 10.29, 10.29, 10.88, 10.88]})
    df = pd.DataFrame({"bit_depth": [3808.0], "hole_depth": [3808.0], "ecd": [10.33], "mw": [9.2]},
                      index=pd.DatetimeIndex(["2026-12-27 12:00"], tz="UTC"))
    m = add_margins(df, ppfg, 1666.0, ecd_col="ecd").iloc[0]
    assert m["fg_bit"] == pytest.approx(10.88) and m["fg_oh"] == pytest.approx(10.29) and 3100 <= m["fg_oh_md"] <= 3234
    k = (3808 * 0.8) / (m["fg_oh_md"] * 0.8) * (m["fg_oh_md"] / 3808)          # TVD sama rasio → k = 1 di sini
    assert m["oh_k"] == pytest.approx(k)
    # TVD tidak sebanding: titik di atas, friksi hanya sampai titik itu
    k2 = float(oh_factor(3808.0, 2745.0, 3150.0, 2700.0))
    assert k2 == pytest.approx(2745 / 2700 * 3150 / 3808)
    e = float(ecd_at_depth(10.33, 9.2, k2))
    assert 9.2 < e < 10.33 and e == pytest.approx(9.2 + 1.13 * k2)
    # di bawah bit: hanya hidrostatik → faktor = TVD_bit / TVD_x
    assert float(oh_factor(3000.0, 2600.0, 3200.0, 2700.0)) == pytest.approx(2600 / 2700)
    ppfg2 = ppfg.assign(tvd=[1500.0, 2682.0, 2682.5, 2717.0, 2717.5, 2760.0])
    m2 = add_margins(df, ppfg2, 1666.0, ecd_col="ecd").iloc[0]
    assert m2["ecd_oh"] < 10.33 and m2["margin_up_oh"] > -0.04
    assert m2["margin_up_bit"] == pytest.approx(10.88 - 10.33)


def test_fg_margin_uses_bit_only_and_weak_point_is_info():
    """Klien 28 Des: "Kita ikut yg di bit sudah membaca FG min berapa, karena yg 10.29 sudah terlewati." Titik FG terendah
    open hole di atas bit hanya info; margin, alert, dan koridor memakai FG di bit."""
    h = rig_frame()
    md = float(h["bit_depth"].iloc[-1])
    ppfg = pd.DataFrame({"md": [0.0, md - 1500, md - 1499, md - 1400, md - 1399, md + 3000],
                         "pp": 8.0, "sfg": 8.0, "fg_min": [12.0, 12.0, 10.75, 10.75, 12.0, 12.0]})
    x = md - 1500
    ppfg["tvd"] = [0.0, x, x + 0.5, x + 50, x + 50.5, x + 100]
    r = fc.forecast(h, [{"op": "circ", "hours": 1}], fake_predict, SURVEY, ppfg, md - 3000, None, {})
    tl, s = r["timeline"], r["summary"]
    w = fc.window_table(tl, ppfg, md - 3000)["end"]
    assert w["fg"] == pytest.approx(12.0) and w["fg_at"] == "bit"
    assert w["m_fg"] == pytest.approx(12.0 - w["ecd"], abs=0.011)
    assert w["fg_oh"] == pytest.approx(10.75) and md - 1500 <= w["fg_oh_md"] <= md - 1399      # info saja
    assert (tl["margin_fg"] - (tl["fg_bit"] - tl["ecd"])).abs().max() < 1e-9
    assert s["margin_min"]["kind"] != "FG open hole (loss)" and "at_md" not in s["margin_min"]


def test_fg_margin_in_casing_reads_hole_bottom_with_ecd_there():
    """Bit di dalam casing (tripping): FG di bit tertutup casing → FG di dasar lubang terhadap ECD di sana."""
    from app.core.margins import add_margins
    ppfg = pd.DataFrame({"md": [0.0, 3000.0, 6000.0], "tvd": [0.0, 3000.0, 4000.0], "pp": 8.0, "sfg": 8.0, "fg_min": [13.0, 11.0, 11.0]})
    df = pd.DataFrame({"bit_depth": [1500.0], "hole_depth": [5000.0], "ecd": [10.0], "mw": [9.5]},
                      index=pd.DatetimeIndex(["2026-12-28 00:00"], tz="UTC"))
    m = add_margins(df, ppfg, 2000.0, ecd_col="ecd").iloc[0]
    k = 1500.0 / (3000.0 + 2000.0 / 3000.0 * 1000.0)              # hanya hidrostatik di bawah bit
    assert m["fg_md"] == pytest.approx(11.0) and m["md_k"] == pytest.approx(k)
    assert m["margin_up"] == pytest.approx(11.0 - (9.5 + 0.5 * k))


def test_pumps_off_plan_reports_esd_not_hypothetical_circulation():
    """Klien 28 Des (BEKA 0259 POOH): rencana pumps off — PNG & "Di akhir rencana" tampil 10,23 (ECD seandainya sirkulasi),
    layar live MW 9,2. Garis laporan (ecd_line) dan tabel akhir rencana = ESD ≈ MW tanpa pita; sambung pipa tetap dijembatani."""
    hist = rig_frame()
    ppfg = pd.DataFrame({"md": [0.0, 20000.0], "pp": [8.5, 8.5], "sfg": [9.0, 9.0], "fg_min": [14.0, 14.0]})
    tl = fc.forecast(hist, [{"op": "static", "hours": 2}], fake_predict, SURVEY, ppfg, None, None, {})["timeline"]
    assert (tl["ecd_line"] == tl["mw"]).all() and (tl["ecd_p90"] == tl["mw"]).all() and (tl["ecd_p10"] == tl["mw"]).all()
    assert (tl["ecd_circ_all"] > tl["mw"] + 0.3).all()                          # nilai seandainya sirkulasi tetap ada
    e = fc.window_table(tl, ppfg)["end"]
    assert e["ecd"] == pytest.approx(MW) and e["apl"] == pytest.approx(0) and e["m_fg"] == pytest.approx(14.0 - MW)
    start = hist["hole_depth"].iloc[-1]
    d = fc.forecast(hist, [{"op": "drill", "to_md": start + 200, "hours": 4, "rop": 60}], fake_predict, SURVEY, ppfg, None, None, {})["timeline"]
    conn = d["op"] == "sambung"
    assert conn.any() and (d.loc[conn, "ecd_line"] > d.loc[conn, "mw"] + 0.3).all()   # sambung pipa: tidak turun ke MW
