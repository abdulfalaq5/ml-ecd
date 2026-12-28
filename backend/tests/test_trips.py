"""Uji trip performance (app/core/trips.py) dengan trip sintetis: in-slip & out-of-slip yang diketahui."""
import numpy as np
import pandas as pd
import pytest

from app.core import trips as tp

BLOCK, STRING = 20.0, 120.0


def synth_trip(direction="TIH", n_stands=20, in_s=180, out_s=90, step=2, start_md=3000.0, hole=8000.0, stand_ft=93.0,
               stop_after=None, stop_s=1800):
    """Trip sintetis: tiap stand = in-slip `in_s` detik (bit diam, hookload = block) lalu out-of-slip `out_s` detik
    (bit bergerak satu stand, hookload = berat string)."""
    t, hk, bit = [], [], []
    now, md = 0.0, start_md
    sgn = 1 if direction == "TIH" else -1
    for k in range(n_stands):
        dur_in = stop_s if stop_after is not None and k == stop_after else in_s
        for _ in range(int(dur_in / step)):
            t.append(now); hk.append(BLOCK + np.random.default_rng(len(t)).normal(0, 1)); bit.append(md); now += step
        m = int(out_s / step)
        for j in range(m):
            t.append(now); hk.append(STRING); bit.append(md + sgn * stand_ft * (j + 1) / m); now += step
        md += sgn * stand_ft
    idx = pd.Timestamp("2026-11-01", tz="UTC") + pd.to_timedelta(t, unit="s")
    return pd.DataFrame({"hookload": hk, "bit_depth": bit, "hole_depth": hole, "flow_in": 0.0}, index=idx)


@pytest.mark.parametrize("direction", ["TIH", "TOH"])
def test_medians_match_known_slip_times(direction):
    r = tp.analyze(synth_trip(direction))
    s = r["summary"][direction]
    assert s["in_med"] == pytest.approx(3.0, abs=0.1) and s["out_med"] == pytest.approx(1.5, abs=0.1)
    assert s["trips"] == 1 and r["trips"][0]["dir"] == direction
    assert r["block_klb"] == pytest.approx(BLOCK, abs=3)
    # stand pertama tidak punya in-slip sebelumnya? ada (trip diawali in-slip), jadi semua stand terhitung
    assert s["n_out"] == 20 and s["n_in"] == 20


def test_long_stop_not_in_median_and_counted():
    r = tp.analyze(synth_trip(stop_after=10, stop_s=1800))
    s, trp = r["summary"]["TIH"], r["trips"][0]
    assert s["in_med"] == pytest.approx(3.0, abs=0.1) and s["n_in"] == 19
    assert trp["stops"] == 1 and trp["stands"] == 20


def test_trip_rates_and_depth():
    r = tp.analyze(synth_trip(n_stands=20))
    trp = r["trips"][0]
    assert trp["md_from"] == 3000 and trp["md_to"] == pytest.approx(3000 + 20 * 93, abs=1)
    assert trp["stands_per_h"] == pytest.approx(20 / (20 * 270 / 3600), rel=0.05)    # siklus 270 dtk
    assert trp["ft_per_h_moving"] == pytest.approx(93 / (90 / 3600), rel=0.05)


def test_near_bottom_and_coarse_data_excluded():
    r = tp.analyze(synth_trip(hole=3050.0))          # bit < 100 ft dari dasar sepanjang trip → bukan trip
    assert not r["summary"]
    coarse = synth_trip().iloc[::40]                  # ±80 detik/sampel (seperti rig LAS PDSI 53.2)
    r = tp.analyze(coarse)
    assert not r["summary"] and "terlalu kasar" in r["warnings"][0]


def test_cycle_jph_and_targets():
    r = tp.analyze(synth_trip(n_stands=20, stand_ft=62.0), shoe_md=3600.0,
                   targets={"gross_ft_h": 525, "stand": {"cased": {"jph": 15, "in_min": 2.5, "move_min": 1.0}}})
    st = pd.DataFrame(r["stands"])
    # siklus out-of-slip → out-of-slip = in 180 + out 90 dtk → 13,3 stand/jam; stand terakhir tanpa siklus
    assert st["cycle_min"].dropna().median() == pytest.approx(4.5, abs=0.1) and st["cycle_min"].isna().sum() == 1
    k = r["kpi"]["TIH"]
    assert set(k) == {"all", "cased", "open"}
    c = k["cased"]
    assert c["jph_med"] == pytest.approx(13.3, abs=0.3) and c["target"]["jph"] == 15 and c["target"]["manual"]["jph"]
    assert c["vs"]["jph"] < 0 and c["vs"]["in_min"] == pytest.approx(20, abs=3)
    assert c["gross_ft_h"] == pytest.approx(62 / (270 / 3600), rel=0.05)
    # open hole tanpa target manual → dibandingkan dengan P75/P25 data sendiri
    o = k["open"]
    assert not o["target"]["manual"]["jph"] and o["target"]["jph"] == o["jph_p75_data"]
    assert set(st["crew"]) <= {"AM", "PM"}


def test_slow_moving_flags_drag_and_joint_mode():
    r = tp.analyze(synth_trip(n_stands=12, out_s=300, stand_ft=40.0), unit="joint",
                   targets={"gross_ft_h": 525, "joint": {"open": {"move_min": 1.0, "in_min": 3.0}}}, shoe_md=1000.0)
    k = r["kpi"]["TIH"]["open"]
    assert k["n"] == 12 and any("drag" in n for n in k["notes"]) and any("kondisi lubang" in n for n in k["notes"])
    assert not tp.analyze(synth_trip(n_stands=12, stand_ft=40.0))["summary"]   # mode stand: 40 ft bukan stand


def test_deviation_fills_missing_dls(monkeypatch):
    from types import SimpleNamespace
    from app.routers import trips as rt
    sv = pd.DataFrame({"md": [0, 1000, 2000], "tvd": [0, 1000, None], "inc": [0, 0, 30], "azi": [0, 0, 0], "dls": [None, None, None]})
    monkeypatch.setattr(rt, "_well", lambda db, wid: SimpleNamespace(id=1, name="X", shoe_md=1500.0, sections=[]))
    monkeypatch.setattr(rt, "load_survey", lambda db, wid: sv)
    r = rt.deviation(1, db=None, _=None)
    assert r["dls_computed"] and r["survey"][-1]["dls"] == pytest.approx(3.0, abs=1e-6)
    assert r["survey"][-1]["tvd"] == pytest.approx(1000 + 1000 / (np.pi / 6) * 0.5, abs=0.1)


def test_light_shallow_string_stands_detected():
    """GW339 TIH 16 Nov: BHA + stand pertama hanya +4–10 klb di atas block (ambang tetap block+15 tidak tercapai).
    Margin adaptif (½ berat string, min 3 klb) membaca stand dari permukaan; string berat tetap block + 15."""
    d = synth_trip(n_stands=30, start_md=200.0, stand_ft=62.0)
    md = d["bit_depth"]
    d.loc[d["hookload"] > BLOCK + 5, "hookload"] = BLOCK + 4 + md * 0.01     # 200 ft → +6 klb, 2.060 ft → +24,6 klb
    r = tp.analyze(d)
    trp = r["trips"][0]
    assert trp["stands"] == 30 and trp["md_from"] == 200
    assert r["summary"]["TIH"]["in_med"] == pytest.approx(3.0, abs=0.1)
    assert tp.analyze(synth_trip())["threshold_klb"] == pytest.approx(r["block_klb"] + 15, abs=3)


def test_single_joint_laydown_needs_joint_mode_and_warns():
    """GW339 1 Des: TOH lay down DP single (±31 ft) → mode stand tidak menghitung, beri peringatan; mode joint menghitung."""
    df = synth_trip("TOH", n_stands=20, stand_ft=31.0)
    r = tp.analyze(df, unit="stand")
    assert not r["trips"] and any("single joint" in w for w in r["warnings"])
    r = tp.analyze(df, unit="joint")
    assert r["trips"][0]["stands"] == 20
    r = tp.analyze(df, unit="auto")                       # klien 10 Des: otomatis jadi single
    assert r["unit"] == "joint" and r["auto_from"] == "stand" and r["trips"][0]["stands"] == 20 and not r["warnings"]
    r = tp.analyze(synth_trip("TIH", n_stands=20, stand_ft=62.0), unit="auto")
    assert r["unit"] == "stand" and "auto_from" not in r and r["trips"][0]["stands"] == 20
    mixed = pd.concat([synth_trip("TIH", n_stands=20, stand_ft=62.0),
                       synth_trip("TOH", n_stands=20, stand_ft=31.0).pipe(lambda d: d.set_axis(d.index + pd.Timedelta(days=1)))])
    r = tp.analyze(mixed, unit="auto")                    # campuran: tetap stand, trip single disebut
    assert r["unit"] == "stand" and r["single_trips"] == 1 and any("Trip single joint juga" in w for w in r["warnings"])


def test_double_stand_with_late_hookload_rise_counted():
    """GW339 1 Des: hookload naik setelah bit sudah bergerak beberapa ft → gerak dalam segmen 50–54 ft (dulu terbuang
    dengan batas 55 ft); gerak diukur dari posisi bit di slips."""
    df = synth_trip("TIH", n_stands=20, stand_ft=62.0, out_s=90)
    moving = df["hookload"] > 50
    first = moving & ~moving.shift(1, fill_value=False)
    late = first | first.shift(1, fill_value=False) | first.shift(2, fill_value=False) | first.shift(3, fill_value=False)
    df.loc[late, "hookload"] = BLOCK      # 4 sampel pertama gerak (±11 ft) masih terbaca in-slip
    r = tp.analyze(df, unit="stand")
    assert r["trips"] and r["trips"][0]["stands"] >= 19


def test_all_target_uses_manual_cased_open():
    """Klien 9 Des: target manual cased/open harus dipakai juga di filter Semua (berbobot jumlah stand)."""
    from app.core.trips import all_target
    by = {"cased": {"n": 30, "jph_p75_data": 14.0, "in_p25_data": 2.0, "move_p25_data": 1.5},
          "open": {"n": 10, "jph_p75_data": 12.0, "in_p25_data": 2.5, "move_p25_data": 2.0}}
    man = {"cased": {"jph": 10.0, "in_min": None, "move_min": None}, "open": {"jph": None, "in_min": None, "move_min": None}}
    out = all_target(by, man)
    assert out["jph"] == round((10.0 * 30 + 12.0 * 10) / 40, 2)   # open tanpa manual → P75 data open
    assert out["in_min"] is None and out["move_min"] is None       # tidak ada manual → P25 data gabungan


def test_rig_target_mode_uses_bench_and_falls_back_to_period():
    """Klien 10 Des: target = acuan historis rig (SLB Rig_Section_P75/P25); tanpa acuan → P75/P25 data periode."""
    df = synth_trip("TIH", n_stands=20, stand_ft=62.0)
    bm = {"info": {"rig": "R1"}, "TIH": {"cased": {"jph": 30.0, "in_min": 1.5, "move_min": 0.5, "n": 400, "scope": "section"},
                                         "open": {"jph": 30.0, "in_min": 1.5, "move_min": 0.5, "n": 400, "scope": "section"}}}
    r = tp.analyze(df, unit="stand", shoe_md=20000, target_mode="rig", bench=lambda u: bm)
    k = r["kpi"]["TIH"]["cased"]
    assert r["kpi"]["TIH"]["all"]["target"]["jph"] == 30.0
    assert not any(k["target"]["manual"][m] for m in ("jph", "in_min", "move_min"))   # acuan rig bukan "manual"
    assert r["bench"]["rig"] == "R1" and k["target"]["jph"] == 30.0 and k["target"]["source"]["jph"] == "rig"
    r = tp.analyze(df, unit="stand", shoe_md=20000, target_mode="rig", bench=lambda u: {"info": {}})
    k = r["kpi"]["TIH"]["cased"]
    assert k["target"]["source"]["jph"] == "period" and k["target"]["jph"] == k["jph_p75_data"]


def test_trip_auto_label_and_manual_override():
    t = lambda d, ft, pump, a=0, b=5: {"dir": d, "ft_med": ft, "pumping_pct": pump, "start": f"2026-12-01T{a:02d}:00:00+00:00",
                                       "end": f"2026-12-01T{b:02d}:00:00+00:00"}
    assert tp.auto_label(t("TIH", 40.2, 60)) == "casing"         # fill-up casing sambil memompa tetap casing
    assert tp.auto_label(t("TOH", 40.2, 0)) == "dp" and tp.auto_label(t("TIH", 31, 0)) == "dp"
    assert tp.auto_label(t("TIH", 62, 80)) == "cleanout" and tp.auto_label(t("TIH", 62, 10)) == "dp"
    man = [{**t("TIH", 0, 0, 2, 6), "label": "other"}]
    r = tp.apply_labels([t("TIH", 62, 0, 1, 5), t("TOH", 62, 0, 1, 5), t("TIH", 62, 0, 6, 9)], man)
    assert [x["label"] for x in r] == ["other", "dp", "dp"] and [x["label_auto"] for x in r] == [False, True, True]


def test_shallow_pooh_from_bottom_counted():
    """BEKA 0259 22" (18 Des): POOH 474 → 146 ft dari dasar 504 ft. Stand pertama < 100 ft dari dasar tetap stand POOH,
    dan trip dangkal cukup 3 stand."""
    r = tp.analyze(synth_trip("TOH", n_stands=4, start_md=474.0, hole=504.0, stand_ft=57.0))
    assert r["summary"]["TOH"]["trips"] == 1 and r["trips"][0]["stands"] == 4 and r["trips"][0]["md_from"] == 474
    # turun satu stand dekat dasar (sambungan saat bor) tetap bukan trip
    assert not tp.analyze(synth_trip("TIH", n_stands=4, start_md=300.0, hole=504.0, stand_ft=50.0))["summary"]
    # klien 19 Des: syarat 3 stand juga di bagian dalam; 2 stand belum trip
    assert tp.analyze(synth_trip("TOH", n_stands=3, start_md=5000.0, hole=8000.0))["summary"]["TOH"]["trips"] == 1
    assert not tp.analyze(synth_trip("TOH", n_stands=2, start_md=5000.0, hole=8000.0))["summary"]


def test_shallow_casing_run_auto_single_from_three_joints():
    """BDSI 61 18 Des: casing 18-5/8" baru 4 joint saat upload (111 → 242 ft) → otomatis single, tidak menunggu 5."""
    df = synth_trip("TIH", n_stands=4, start_md=76.0, hole=502.0, stand_ft=35.0)
    r = tp.analyze(df, unit="auto")
    assert r["unit"] == "joint" and r["trips"] and r["trips"][0]["stands"] == 4
    # dalam juga cukup 3 (klien 19 Des); 2 single belum
    assert tp.analyze(synth_trip("TIH", n_stands=3, start_md=3000.0, hole=8000.0, stand_ft=35.0), unit="auto")["unit"] == "joint"
    assert not tp.analyze(synth_trip("TIH", n_stands=2, start_md=3000.0, hole=8000.0, stand_ft=35.0), unit="auto")["trips"]


def test_rolling_line_starts_at_first_stand():
    r = tp.analyze(synth_trip("TOH", n_stands=6, start_md=474.0, hole=504.0, stand_ft=57.0))
    assert r["stands"][0]["jph_roll"] is not None


def _stands_df(df, params=None):
    r = tp.analyze(df, params)
    return pd.DataFrame(r["stands"]), r


def test_hookload_vs_depth_setdown_and_slip_artefact():
    """Klien 20 Des: TIH set-down = median slack-off − min saat bergerak. Sampel saat slips dipasang (bit masih
    tercatat bergerak ±0,3 ft/dtk, hookload turun ke block) bukan set-down."""
    df = synth_trip("TIH", n_stands=12)
    mv = df["bit_depth"].diff() > 0
    k = np.flatnonzero(mv.to_numpy())
    # set-down nyata 40 klb di tengah stand ke-7 (pipa tetap bergerak)
    stand7 = k[(k > 0)][6 * 45 + 20]
    df.iloc[stand7, df.columns.get_loc("hookload")] = STRING - 40
    df.iloc[stand7 + 1, df.columns.get_loc("hookload")] = STRING - 40
    # artefak: sampel terakhir stand ke-3 hookload sudah turun (slips dipasang), bit bergerak sedikit lalu diam
    end3 = k[3 * 45 - 1]
    df.iloc[end3, df.columns.get_loc("hookload")] = 50.0
    st, r = _stands_df(df)
    assert {"hk_mv", "hk_ext", "hk_base", "hk_xs"} <= set(st.columns)
    top = [x for x in r["hook_top"] if x["dir"] == "TIH"]
    assert top[0]["xs"] == pytest.approx(40, abs=1)
    big = st[st["hk_xs"] > 10]
    assert len(big) == 1


def test_hookload_vs_depth_overpull_toh():
    df = synth_trip("TOH", n_stands=12, start_md=5000.0)
    k = np.flatnonzero((df["bit_depth"].diff() < 0).to_numpy())
    i = k[5 * 45 + 20]
    df.iloc[i:i + 2, df.columns.get_loc("hookload")] = STRING + 25
    st, r = _stands_df(df)
    top = [x for x in r["hook_top"] if x["dir"] == "TOH"]
    assert top[0]["xs"] == pytest.approx(25, abs=1) and top[0]["base"] == pytest.approx(STRING, abs=1)
    assert (st["hk_xs"].fillna(0) < 1).sum() == len(st) - 1


def test_drag_overpull_limits_in_targets():
    """Klien 20 Des: batas drag dan overpull diatur masing-masing (bawaan 5 klb), kosong = bawaan."""
    t = tp.merge_targets(None)
    assert t["drag_klb"] == 5.0 and t["overpull_klb"] == 5.0
    t = tp.merge_targets({"drag_klb": 8.0, "overpull_klb": None})
    assert t["drag_klb"] == 8.0 and t["overpull_klb"] == 5.0


def test_slow_pooh_has_pickup_every_stand():
    """Klien 21 Des (BEKA 0259 TOH 17,5"): cabut pelan ±0,19 ft/dtk (60 ft dalam 320 dtk) → tiap stand tetap punya pick-up."""
    df = synth_trip("TOH", n_stands=10, start_md=1650.0, hole=1666.0, stand_ft=60.0, out_s=320)
    st, _ = _stands_df(df)
    s = st[st["trip"] >= 0]
    assert len(s) == 10 and s["hk_mv"].notna().all()
    assert s["hk_mv"].median() == pytest.approx(STRING, abs=1)


def test_breakover_peak_not_overpull():
    """Klien 22 Des: puncak hookload di 3–4 ft pertama angkat dari slips (break-over) bukan overpull."""
    df = synth_trip("TOH", n_stands=12, start_md=5000.0)
    up = (df["bit_depth"].diff() < 0).to_numpy()
    starts = [i for i in range(1, len(df)) if up[i] and not up[i - 1]]
    for i in starts:   # 2 sampel pertama gerak (±4 ft) +25 klb
        df.iloc[i:i + 2, df.columns.get_loc("hookload")] = STRING + 25
    st, r = _stands_df(df)
    s = st[st["trip"] >= 0]
    assert s["hk_xs"].max() < 2 and s["hk_mv"].median() == pytest.approx(STRING, abs=1)


def test_pickup_read_in_block_window():
    """Klien 24 Des: pick-up dibaca saat block berjalan 6–20 ft; sisa gerak stand (lebih berat) hanya masuk max."""
    df = synth_trip("TOH", n_stands=12, start_md=5000.0)
    up = (df["bit_depth"].diff() < 0).to_numpy()
    starts = [i for i in range(1, len(df)) if up[i] and not up[i - 1]]
    for i in starts:   # gerak > ±21 ft: +4 klb
        j = i + 11
        while j < len(df) and up[j]:
            df.iloc[j, df.columns.get_loc("hookload")] = STRING + 4
            j += 1
    st, _ = _stands_df(df)
    s = st[st["trip"] >= 0]
    assert s["hk_mv"].median() == pytest.approx(STRING, abs=0.5)
    assert s["hk_ext"].median() == pytest.approx(STRING + 4, abs=0.5)
    st2, _ = _stands_df(df, {"pu_win_ft": 1e9})                   # tanpa jendela: median seluruh gerak
    assert st2[st2["trip"] >= 0]["hk_mv"].median() == pytest.approx(STRING + 4, abs=0.5)


def test_rot_points_from_sensor_off_bottom_and_still():
    """Klien 28 Des (BEKA 0259 TOH): rotating weight aktual dari sensor; bukan saat bor (on bottom) atau pipa bergerak."""
    from app.core import trips as tp_
    idx = pd.date_range("2026-12-28", periods=600, freq="2s", tz="UTC")        # 20 menit
    n_ = len(idx)
    bit = np.full(n_, 3080.0)
    bit[:150] = 3751.0                                                          # 0–5 mnt: di dasar (bor) berputar
    bit[300:450] = 3080.0 - np.arange(150) * 0.5                                # 10–15 mnt: pipa ditarik sambil berputar
    bit[450:] = bit[449]
    df = pd.DataFrame({"hookload": np.where(np.arange(n_) < 300, 104.0, 98.0), "bit_depth": bit, "hole_depth": 3751.0,
                       "flow_in": 600.0, "rpm": 15.0}, index=idx)
    pts = tp_.rot_points(df, tp_.DEFAULTS)
    assert [p["md"] for p in pts] == [3080.0, pytest.approx(3005.5, abs=0.1)]
    assert pts[0]["hk"] == 104.0 and pts[0]["pumping"] and 4.5 <= pts[0]["min"] <= 5.1
    assert tp_.rot_points(df.assign(rpm=0.0), tp_.DEFAULTS) == [] and tp_.rot_points(df.drop(columns="rpm"), tp_.DEFAULTS) == []


def test_pump_out_split_stands_counted():
    """Klien 29 Des (BEKA 0259 TOH 28 Des 08:53–13:36): stand dicabut sambil memompa 15–50 mnt, sebagian dalam dua
    potongan ±30 ft dengan slips dipasang di tengah stand → dulu hilang dan trip terputus 08:45 → 13:36."""
    t, hk, bit, fl = [], [], [], []
    now, md, step = 0.0, 3400.0, 2

    def put(n, h, b, f):
        nonlocal now
        for j in range(n):
            t.append(now); hk.append(h); bit.append(b(j)); fl.append(f); now += step

    def pull(ft, secs, f):
        nonlocal md
        m, m0 = int(secs / step), md
        put(m, STRING, lambda j: m0 - ft * (j + 1) / m, f)
        md -= ft

    for k in range(12):
        put(90, BLOCK, lambda j: md, 0.0)                 # sambungan 3 mnt
        if k < 4:
            pull(62.0, 90, 0.0)                           # stand biasa
        elif k % 2:
            pull(30.0, 300, 0.0); put(60, BLOCK, lambda j: md, 0.0); pull(32.0, 1500, 850.0)   # dua potongan, 2 mnt di slips
        else:
            pull(62.0, 1800, 850.0)                       # pump out 30 mnt satu potongan
    idx = pd.Timestamp("2026-12-28", tz="UTC") + pd.to_timedelta(t, unit="s")
    df = pd.DataFrame({"hookload": hk, "bit_depth": bit, "hole_depth": 3751.0, "flow_in": fl}, index=idx)
    r = tp.analyze(df)
    assert len(r["trips"]) == 1 and r["trips"][0]["stands"] == 12
    st = pd.DataFrame(r["stands"])
    assert (st["ft"].between(60, 64)).all() and st["pieces"].max() == 2
    assert st["jph"].iloc[:-1].notna().all()
