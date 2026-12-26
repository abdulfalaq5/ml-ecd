"""Engine stuck-pipe / hole problem (docs Bab 8.2–8.3, PHR-H4). Rules + statistik robust, tanpa look-ahead.

Semua baseline dihitung dari data MASA LALU (rolling, di-shift). Mode cut-off = data dipotong di T sebelum
dipanggil, jadi hasil identik dengan kondisi real-time saat T.
Output: episode deteksi + skor risiko per waktu. Bukan diagnosis; label tetap dikonfirmasi engineer.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import get_settings
from . import evidence

LEVEL_W = {"ADVISORY": 0.3, "WARNING": 0.6, "CRITICAL": 0.9}

DEFAULTS = {
    "baseline_min": 60,          # panjang jendela baseline (mnt)
    "lag_min": 10,               # jeda baseline -> sekarang
    "spp_rise_pct": 10.0,        # pack-off: SPP ternormalisasi naik ≥ x %
    "spp_rise_psi": 350.0,       # klien 17 Des: pack-off juga harus ≥ x psi di atas SPP normal pada flow sama (0 = tidak dipakai)
    # motor stall (klien 25 Des, BEKA 0259: "pressure spike bukan packoff tapi stall motor, WOB ga bisa ditekan lagi"):
    # SPP (dinormalisasi ke flow) melonjak mendadak di atas median 10 mnt sebelumnya saat bit di dasar dengan WOB,
    # lalu WOB jatuh / bit diangkat. Semalam 24–25 Des: +170…+330 psi, WOB 4–8,5 → 0–3,5 klb; ambang 300 psi dari klien.
    "stall_spp_psi": 300.0,      # klien 25 Des: "stall di atas 300 psi spike"
    "stall_base_min": 10,
    "stall_wob_klb": 3.0,        # WOB sebelum lonjakan minimum (bit sedang dibebani)
    "stall_wob_drop": 0.6,       # WOB saat lonjakan < x × WOB sebelumnya, atau bit terangkat > 2 ft
    "stall_offbottom_ft": 15.0,
    "stall_repeat_n": 3,         # ≥ n stall dalam 60 mnt → WARNING (BHA hanging / weight transfer)
    # hanging saat sliding (klien 27 Des, BEKA 0259 26–27 Des 17:00–06:00: slide hampir terus, WOB permukaan 20–38 klb,
    # lubang maju 0–12 ft/jam, SPP turun saat WOB naik = berat tertahan di string; rotate 22:00 46 ft/jam @ 11 klb).
    # Tanpa lonjakan SPP, jadi motor stall / pack-off tidak terpicu.
    "hang_wob_klb": 15.0,        # median WOB permukaan saat slide dalam jendela ≥ x klb
    "hang_rop_fth": 10.0,        # kemajuan lubang dalam jendela ≤ x ft/jam
    "hang_window_min": 30,
    "hang_slide_frac": 0.7,      # ≥ x bagian jendela slide di dasar (pompa hidup, RPM rendah, bit ≤ 5 ft dari dasar)
    "hang_warn_h": 2.0,          # WARNING bila ≥ 75% dari x jam terakhir hanging ...
    "hang_rot_ratio": 0.25,      # ... atau ≥ 75% dari 60 mnt terakhir dengan kemajuan < x × ROP rotate (median 12 jam sebelumnya)
    "torque_k": 4.0,             # torque spike: median + k·MAD
    "torque_rise_kftlb": 3.0,    # klien 17 Des: torque spike juga harus ≥ x kft·lb di atas torque normal (0 = tidak dipakai)
    "overpull_klb": 10.0,          # klien 5 Des: alert bila hookload > 10 klbf di atas pick-up
    "tag_wob_klb": 5.0,
    "ecdv_rise_ppg": 0.2,        # lonjakan ECD ⓥ ≥ x ppg ...
    "ecdv_window_min": 10,       # ... dalam y menit, pada flow/RPM/MW sama
    "ecdv_ignore_after_pumps_min": 10,
    "residual_ppg": 0.3,
    "loss_flowout_drop_pct": 20.0,
    "flowout_min_base_pct": 10.0,  # baseline flow out % minimum agar persentase bermakna
    "flowout_min_change_pct": 5.0, # perubahan absolut minimum (poin %)
    "pit_change_bbl": 5.0,
    "pit_smooth_min": 10,        # klien 25 Des (BEKA 0259): pit dihaluskan median 10 mnt; dip yang pulih < 10 mnt (418 → 375 bbl,
                                 # transfer/surge pit) dulu memicu 107 "loss" ADVISORY semalam padahal flow out stabil 37–40 %
    "ecd_below_mw_ppg": 0.1,     # ECD terukur < MW − x saat pompa hidup = kolom lumpur turun (korroborasi loss)
    "stationary_min": 30,
    "min_duration_min": 1.0,
    # fraksi ΔSPP yang diteruskan ke annulus di bawah sensor saat pack-off. Sementara: GW339 17–24 Nov (DDR: tanpa
    # loss) konsisten dengan ≤ 0,2 (α 0,2 → 1 dari 1.344 titik > FG draft; α 1 → 302). Kalibrasi ulang dgn event lain.
    "po_transmission": 0.2,
}

RECS = {
    "packoff": "cek returns, cavings, SPP vs baseline",
    "hanging": "berat tidak sampai ke bit (weight transfer): kerjakan string / angkat-turunkan, pertimbangkan rotate sebentar atau agitator; cek dogleg & gesekan sliding (T&D), pelumas lumpur; bila berulang tinjau BHA / rencana slide",
    "motor_stall": "kurangi WOB / angkat sedikit sebelum menekan lagi; cek differential motor vs batas stall; bila berulang, tinjau weight transfer (dogleg, gesekan sliding) dan parameter sliding",
    "torque": "pantau torque & RPM, bandingkan dengan baseline per depth",
    "overpull": "bandingkan P/U–S/O dengan baseline per depth",
    "tag": "catat depth tag; cek tight spot / fill",
    "ecdv_spike": "cek silang SPP, torque, overpull, flow out; verifikasi kondisi lubang",
    "residual": "bandingkan ECD terukur vs prediksi; cek cuttings loading",
    "loss": "verifikasi flow out & pit dengan Mud Eng; cek kondisi permukaan",
    "influx": "verifikasi flow check sesuai prosedur well control",
    "differential": "pertimbangkan pergerakan pipa sesuai prosedur; tinjau overbalance",
    "static_mw": "tinjau MW vs batas bawah dengan Mud Eng / Geomechanics",
}
LABELS = {
    "packoff": "SPP naik di flow sama (indikasi pack-off)", "motor_stall": "Motor stall (SPP melonjak, WOB jatuh)",
    "hanging": "Hanging saat sliding (weight transfer)",
    "torque": "Torque spike / stall",
    "overpull": "Overpull P/U", "tag": "Tag / set-down", "ecdv_spike": "Lonjakan ECD ⓥ (flow/RPM/MW sama)",
    "residual": "Residual ECD positif menetap", "loss": "Indikasi loss", "influx": "Indikasi influx",
    "differential": "Pipa diam lama (differential)", "static_mw": "MW statis < batas bawah (pumps off)",
}


def _n(df: pd.DataFrame, minutes: float) -> int:
    if len(df) < 2:
        return 1
    step = df.index.to_series().diff().dt.total_seconds().median() or 30
    step = 30.0 if not np.isfinite(step) or step <= 0 else float(step)
    return max(1, int(round(minutes * 60 / step)))


def _mp(n: int) -> int:
    return min(n, max(3, n // 4))


def _past_median(s: pd.Series, n: int, lag: int) -> pd.Series:
    return s.shift(lag).rolling(n, min_periods=_mp(n)).median()


def _past_mad(s: pd.Series, n: int, lag: int) -> pd.Series:
    med = _past_median(s, n, lag)
    return (s.shift(lag) - med).abs().rolling(n, min_periods=_mp(n)).median()


def _col(df, c):
    return df[c] if c in df else pd.Series(np.nan, index=df.index)


def flags(df: pd.DataFrame, p: dict) -> dict[str, tuple[pd.Series, pd.Series, pd.Series, pd.Series]]:
    """detektor -> (mask, level_series, value, baseline)."""
    nb, lag = _n(df, p["baseline_min"]), _n(df, p["lag_min"])
    st = _col(df, "state").fillna("UNKNOWN")
    pumps = st.isin(["DRILL_ROT", "SLIDE", "REAM", "WASH", "CIRC"])
    flow, spp, tq, rpm = _col(df, "flow_in"), _col(df, "spp"), _col(df, "torque"), _col(df, "rpm")
    hook, wob, bv = _col(df, "hookload"), _col(df, "wob"), _col(df, "block_vel")
    out = {}

    # pack-off: SPP dinormalisasi ke flow (SPP ∝ Q^1.8)
    qref = flow[pumps].median() if pumps.any() else np.nan
    sppn = spp / ((flow / qref).clip(lower=0.2) ** 1.8)
    base = _past_median(sppn.where(pumps), nb, lag)
    rise = (sppn / base - 1) * 100
    excess = (sppn - base) * ((flow / qref).clip(lower=0.2) ** 1.8)    # psi di atas SPP normal pada flow saat itu
    tq_base = _past_median(tq.where(pumps), nb, lag)
    tq_up = tq > tq_base * 1.2
    m = pumps & (rise >= p["spp_rise_pct"]) & (excess >= p.get("spp_rise_psi", 0))

    # motor stall: lonjakan SPP mendadak (vs median 10 mnt sebelumnya, jeda 1 mnt) pada flow stabil, bit ≤ 15 ft dari
    # dasar dengan WOB ≥ 3 klb sebelumnya; saat lonjakan WOB < 0,6 × sebelumnya atau bit sudah terangkat (> 2 ft).
    # Kausal (tanpa look-ahead). Lonjakan ini dikeluarkan dari pack-off (bukan masalah lubang).
    offb = _col(df, "off_bottom")
    ns, l1 = _n(df, p.get("stall_base_min", 10)), _n(df, 1)
    sp_base = _past_median(sppn.where(pumps), ns, l1)
    sp_ex = (sppn - sp_base) * ((flow / qref).clip(lower=0.2) ** 1.8)
    wob_pre = _past_median(wob.where(pumps), _n(df, 3), l1)
    off_pre = offb.shift(l1).rolling(_n(df, 3), min_periods=1).min()
    q_pre = _past_median(flow.where(pumps), _n(df, 5), l1)
    q_ok = (flow - q_pre).abs() <= 0.05 * q_pre.abs().clip(lower=50)
    warm = _col(df, "t_pumps_on").fillna(99) >= 3
    released = (wob < p.get("stall_wob_drop", 0.6) * wob_pre) | (offb > 2)
    pattern = (pumps & warm & q_ok & (wob_pre >= p.get("stall_wob_klb", 3))
               & (off_pre <= p.get("stall_offbottom_ft", 15)) & (offb <= p.get("stall_offbottom_ft", 15) + 15) & released)
    stall = pattern & (sp_ex >= p.get("stall_spp_psi", 300))
    onset = stall & ~stall.shift(1, fill_value=False)
    n60 = onset.astype(int).rolling(_n(df, 60), min_periods=1).sum()
    s_lvl = pd.Series(np.where(n60 >= p.get("stall_repeat_n", 3), "WARNING", "ADVISORY"), index=df.index)
    out["motor_stall"] = (stall, s_lvl, sp_ex, sp_base)
    # pola stall di bawah ambang alert (≥ ½ ambang, WOB jatuh di dasar) juga bukan pack-off: tidak di-alert, tidak dihitung pack-off
    near_stall = (pattern & (sp_ex >= 0.5 * p.get("stall_spp_psi", 300))).astype(int).rolling(_n(df, 10), min_periods=1).max().astype(bool)
    m = m & ~near_stall
    lvl = pd.Series(np.where(tq_up, "WARNING", "ADVISORY"), index=df.index)
    out["packoff"] = (m, lvl, rise, pd.Series(p["spp_rise_pct"], index=df.index))

    # hanging saat sliding: slide di dasar (tanpa syarat ROP > 0 — state SLIDE butuh ROP, saat hanging ROP sering 0),
    # WOB permukaan tinggi, lubang hampir tidak maju dalam jendela. Kausal: semua jendela ke belakang.
    nh = _n(df, p.get("hang_window_min", 30))
    slide_b = (flow > get_settings().flow_min_gpm) & (offb <= 5) & (rpm < 15) & wob.notna()
    sfrac = slide_b.astype(float).rolling(nh, min_periods=_mp(nh)).mean()
    wob_s = wob.where(slide_b).rolling(nh, min_periods=_mp(nh)).median()
    hole_c = _col(df, "hole_reached") if "hole_reached" in df else _col(df, "hole_depth")
    win_h = p.get("hang_window_min", 30) / 60
    adv = ((hole_c - hole_c.shift(nh)).clip(lower=0) / win_h)
    raw = slide_b & (sfrac >= p.get("hang_slide_frac", 0.7)) & (wob_s >= p.get("hang_wob_klb", 15)) & (adv <= p.get("hang_rop_fth", 10))
    # tahan 10 mnt melewati angkat pipa singkat (working string) supaya satu kejadian tidak pecah jadi puluhan episode
    hang = raw.astype(int).rolling(_n(df, 10), min_periods=1).max().astype(bool) & slide_b.rolling(_n(df, 10), min_periods=1).max().astype(bool) & (flow > get_settings().flow_min_gpm)
    rot_rop = _col(df, "rop").where(st == "DRILL_ROT").rolling(_n(df, 12 * 60), min_periods=_n(df, 10)).median()
    nw = _n(df, 60 * p.get("hang_warn_h", 2))
    long = raw.astype(float).rolling(nw, min_periods=1).sum() >= 0.75 * nw
    n1 = _n(df, 60)
    long1 = raw.astype(float).rolling(n1, min_periods=1).sum() >= 0.75 * n1
    slow = rot_rop.notna() & (rot_rop >= 20) & (adv < p.get("hang_rot_ratio", 0.25) * rot_rop) & long1
    out["hanging"] = (hang, pd.Series(np.where(long | slow, "WARNING", "ADVISORY"), index=df.index), adv, rot_rop)

    # torque spike / stall
    tmed, tmad = _past_median(tq.where(rpm > 5), nb, lag), _past_mad(tq.where(rpm > 5), nb, lag)
    thr = tmed + p["torque_k"] * (tmad * 1.4826).clip(lower=0.3)
    rpm_prev = _past_median(rpm, _n(df, 5), 1)
    stall = (rpm_prev > 10) & (rpm < 0.3 * rpm_prev) & (tq > tmed)
    m = ((tq > thr) & (tq - tmed >= p.get("torque_rise_kftlb", 0)) & (rpm > 5)) | stall
    out["torque"] = (m, pd.Series(np.where(stall, "WARNING", "ADVISORY"), index=df.index), tq, thr)

    # overpull: saat pipa bergerak naik (block_vel < 0). Baseline pick-up dipisah per mode putaran (klien 17 Des,
    # KOTABATAK): back-ream berputar ±108–111 klb, tarik tanpa putaran ±120–131 klb. Baseline campuran membuat setiap
    # stand tanpa putaran terbaca overpull +20–26 klb. Tanpa baseline mode yang sama → tidak dinilai.
    up = bv < -0.5
    rot = rpm > 5
    pu_base = _past_median(hook.where(up & rot), nb * 2, lag).where(rot, _past_median(hook.where(up & ~rot), nb * 2, lag))
    op = hook - pu_base
    m = up & (op >= p["overpull_klb"])
    out["overpull"] = (m, pd.Series(np.where(op >= 2 * p["overpull_klb"], "WARNING", "ADVISORY"), index=df.index), hook, pu_base)

    # tag / set-down: bergerak turun, belum di bottom, WOB naik relatif baseline (drag ream/wash normal tidak dihitung)
    offb = _col(df, "off_bottom")
    down = (bv > 0.5) & (offb > 2)
    wob_base = _past_median(wob.where(down), nb, lag).fillna(0)
    m = down & ((wob - wob_base) >= p["tag_wob_klb"])
    out["tag"] = (m, pd.Series("ADVISORY", index=df.index), wob, wob_base)

    # lonjakan ECD ⓥ: naik ≥ x ppg dalam y mnt pada flow/RPM/MW sama; abaikan awal pompa hidup
    # keluaran model mentah (ecd_model): kalibrasi ke PWD tidak boleh menimbulkan / menelan lonjakan
    ecdv = df["ecd_model"] if "ecd_model" in df else df.get("ecd_pred")
    if ecdv is not None:
        e = ecdv
        w = _n(df, p["ecdv_window_min"])
        prev_e = e.shift(w).rolling(w, min_periods=min(w, max(2, w // 3))).median()
        prev_q = flow.shift(w).rolling(w, min_periods=min(w, max(2, w // 3))).median()
        prev_r = rpm.shift(w).rolling(w, min_periods=min(w, max(2, w // 3))).median()
        mw = _col(df, "mw")
        same = ((flow - prev_q).abs() <= 0.05 * prev_q.abs().clip(lower=50)) & \
               ((rpm - prev_r).abs() <= np.maximum(5, 0.15 * prev_r.abs())) & (mw.diff(w).abs().fillna(0) < 0.05)
        settled = _col(df, "t_pumps_on") >= p["ecdv_ignore_after_pumps_min"]
        d = e - prev_e
        m = pumps & settled & same & (d >= p["ecdv_rise_ppg"])
        out["ecdv_spike"] = (m, pd.Series(np.where(d >= 2 * p["ecdv_rise_ppg"], "WARNING", "ADVISORY"), index=df.index), d, prev_e)

    # residual ECD (hanya bila ada label)
    if "ecd" in df and ecdv is not None and df["ecd"].notna().any():
        r = (df["ecd"] - ecdv).rolling(_n(df, 5), min_periods=min(2, _n(df, 5))).median()
        m = pumps & (r >= p["residual_ppg"])
        out["residual"] = (m, pd.Series("ADVISORY", index=df.index), r, pd.Series(p["residual_ppg"], index=df.index))

    # loss / influx
    fo, pit = _col(df, "flow_out_pct"), _col(df, "active_pit")
    fo_base = _past_median(fo.where(pumps), nb, lag)
    q_base = _past_median(flow.where(pumps), nb, lag)
    steady = (flow - q_base).abs() <= 0.05 * q_base.abs().clip(lower=50)
    w10 = _n(df, 10)
    # pit dihaluskan (median) lalu dikoreksi volume lubang baru yang dibor dalam 10 mnt (lumpur mengisi lubang, bukan loss):
    # kapasitas lubang bbl/ft = d² / 1029,4 (12,25" → 0,146 bbl/ft; 100 ft/jam ≈ 2,4 bbl per 10 mnt)
    ns = _n(df, p.get("pit_smooth_min", 10))
    pit_s = pit.rolling(ns, min_periods=_mp(ns), center=False).median() if ns > 1 else pit
    hole_c = _col(df, "hole_reached") if "hole_reached" in df else _col(df, "hole_depth")
    cap = (_col(df, "hole_size").fillna(8.5) ** 2 / 1029.4) if "hole_size" in df else 0.0
    drilled = (hole_c - hole_c.shift(w10)).clip(lower=0, upper=500).fillna(0) * cap
    dpit = pit_s - pit_s.shift(w10) + drilled
    # flow out % (paddle) bising di nilai kecil: 2 % -> 1 % bukan "turun 50 %". Butuh baseline bermakna dan
    # perubahan absolut minimum. Satu indikator = ADVISORY, flow out + pit bersamaan = WARNING (korroborasi).
    valid_fo = fo_base >= p["flowout_min_base_pct"]
    dfo = fo_base - fo
    drop = (dfo / fo_base.abs().clip(lower=1) * 100).where(valid_fo)
    fo_down = (drop >= p["loss_flowout_drop_pct"]) & (dfo >= p["flowout_min_change_pct"])
    fo_up = (-drop >= p["loss_flowout_drop_pct"]) & (-dfo >= p["flowout_min_change_pct"])
    loss = pumps & steady & (fo_down | (dpit <= -p["pit_change_bbl"]))
    # ECD terukur di bawah MW saat pompa hidup: tekanan annulus < kolom penuh -> level lumpur turun. Hanya penguat
    # (bisa juga MW salah titik di batas section), jadi menaikkan loss ADVISORY -> WARNING, bukan alarm sendiri.
    ecd_low = pumps & ((_col(df, "mw") - _col(df, "ecd")) >= p["ecd_below_mw_ppg"])
    if "ecd_stale" in df:
        ecd_low &= ~df["ecd_stale"].fillna(False).astype(bool)
    both = (fo_down & (dpit <= -p["pit_change_bbl"])) | (loss & ecd_low)
    out["loss"] = (loss, pd.Series(np.where(both, "WARNING", "ADVISORY"), index=df.index), fo, fo_base)
    gain = pumps & steady & fo_up & (dpit >= p["pit_change_bbl"])
    out["influx"] = (gain, pd.Series("CRITICAL", index=df.index), fo, fo_base)

    # pipa diam lama
    still = (bv.abs() < 0.05) & (_col(df, "bit_depth").diff().abs().fillna(0) < 0.1)
    grp = (still != still.shift()).cumsum()
    step = df.index.to_series().diff().dt.total_seconds().median() if len(df) > 1 else 30.0
    step = 30.0 if not np.isfinite(step) or step <= 0 else float(step)
    dur = still.groupby(grp).cumsum() * step  # detik (langkah sebenarnya, bukan dibulatkan per menit)
    m = still & (dur / 60 >= p["stationary_min"]) & (offb > 2)
    out["differential"] = (m, pd.Series("ADVISORY", index=df.index), dur / 60, pd.Series(p["stationary_min"], index=df.index))

    # MW statis < batas bawah saat pumps off
    if "margin_static" in df:
        ms = df["margin_static"]
        m = (~pumps) & (ms < 0)
        out["static_mw"] = (m, pd.Series("WARNING", index=df.index), ms, pd.Series(0.0, index=df.index))
    return out


LOSS_NOTE_NO_PWD = ("Tanpa ECD terukur (PWD): ECD ⓥ mengasumsikan kolom lumpur penuh. Saat loss level annulus turun, "
                    "tekanan nyata bisa lebih rendah dari ECD ⓥ (\"belok kiri\", bisa < MW) — cek margin ke PP.")
LOSS_NOTE_BELOW_MW = "ECD terukur di bawah MW: level lumpur annulus turun — cek margin ECD terukur ke PP."


def loss_note(df: pd.DataFrame, a, b) -> dict:
    """Catatan untuk episode loss (klien 27 Nov: saat loss ECD 'belok kiri', biasanya masih di atas PP).
    Tanpa PWD sistem tidak melihat penurunan tekanan itu, jadi diberi tahu; overbalance statis MW − PP ditampilkan
    sebagai cadangan yang tersisa bila kolom masih penuh."""
    seg = df.loc[a:b]
    ecd = _col(seg, "ecd").where(_col(seg, "ecd").between(7, 20))
    if "ecd_stale" in seg:
        ecd = ecd.where(~seg["ecd_stale"].fillna(False).astype(bool))
    ms = _col(seg, "margin_static").dropna()
    ob = ms.median() if len(ms) else np.nan
    extra = {"overbalance_static": None if pd.isna(ob) else round(float(ob), 2)}
    tail = "" if pd.isna(ob) else f" Overbalance statis MW − PP ≈ {ob:.2f} ppg (bila kolom penuh)."
    if ecd.notna().mean() < 0.5:
        return {"no_pwd": True, "note": LOSS_NOTE_NO_PWD + tail, **extra}
    low = (_col(seg, "mw") - ecd) >= DEFAULTS["ecd_below_mw_ppg"]
    if low.any():
        mg = (ecd - _col(seg, "lower_bit")).dropna()
        m = mg.min() if len(mg) else np.nan
        t2 = "" if pd.isna(m) else f" Margin ECD terukur ke PP min {m:.2f} ppg."
        return {"no_pwd": False, "note": LOSS_NOTE_BELOW_MW + t2, **extra}
    return {"no_pwd": False, **extra}


def packoff_potential(df: pd.DataFrame, fl: dict, alpha: float = DEFAULTS["po_transmission"]) -> pd.DataFrame:
    """ECD potensial di bawah sensor saat pack-off (sumbatan di bit/stabilizer).

    Sensor PWD ±40–45 ft di belakang bit (klien 28 Nov): sumbatan di bit/stabilizer tidak terbaca ECD terukur, tetapi
    SPP melihatnya. ΔSPP = kelebihan SPP terhadap baseline pada flow yang sama (detektor pack-off).
      ecd_po    = ECD acuan + α · ΔSPP / (0,052 · TVD bit)   estimasi (α = po_transmission)
      ecd_po_hi = ECD acuan + ΔSPP / (0,052 · TVD bit)       batas atas, skenario sumbatan total
    Hanya saat detektor pack-off aktif. Sebagian ΔSPP bisa dari motor/bit (uji 13 sumur: ECD terukur tidak ikut naik)."""
    out = pd.DataFrame(index=df.index, columns=["spp_excess", "ecd_po", "ecd_po_hi"], dtype=float)
    if "packoff" not in fl:
        return out
    m, _, rise, _ = fl["packoff"]
    spp, tvd = _col(df, "spp"), _col(df, "tvd_bit")
    ref = _col(df, "ecd").fillna(_col(df, "ecd_pred"))
    ex = (spp * rise / (100 + rise)).where(m.fillna(False).astype(bool) & (rise > 0))
    d = ex / (0.052 * tvd.where(tvd > 100))
    out["spp_excess"] = ex
    out["ecd_po"] = ref + alpha * d
    out["ecd_po_hi"] = ref + d
    return out


def _po_note(df: pd.DataFrame, seg: slice, alpha: float) -> dict:
    if "ecd_po" not in df:
        return {}
    po = df["ecd_po"].loc[seg]
    if po.notna().sum() == 0:
        return {}
    i = po.idxmax()
    fg = df["fg_bit"].loc[i] if "fg_bit" in df else np.nan
    o = {"ecd_po_max": round(float(po.loc[i]), 2), "ecd_po_hi_max": round(float(df["ecd_po_hi"].loc[i]), 2),
         "spp_excess_max": round(float(df["spp_excess"].loc[i]), 0), "po_alpha": alpha}
    txt = (f"ECD di bawah sensor ±{o['ecd_po_max']:.2f} ppg ({alpha:.0%} dari ΔSPP {o['spp_excess_max']:.0f} psi; "
           f"batas atas sumbatan total {o['ecd_po_hi_max']:.2f})")
    if pd.notna(fg):
        o["fg_bit"] = round(float(fg), 2)
        txt += f"; FG bit {fg:.2f}" + (" → MELEBIHI FG" if po.loc[i] > fg else "")
    o["po_note"] = txt
    return o


LEVEL_ORDER = ["ADVISORY", "WARNING", "CRITICAL"]


def criteria(p: dict | None = None) -> list[dict]:
    """Kriteria tiap jenis alert dengan ambang yang SEDANG berlaku (DEFAULTS + Pengaturan), untuk laporan.
    Ditulis untuk pembaca laporan; harus sama dengan logika flags() di atas."""
    p = {**DEFAULTS, **(p or {})}
    b, lag = p["baseline_min"], p["lag_min"]
    base = f"baseline = median {b} mnt sebelumnya (jeda {lag} mnt)"
    rows = {
        "packoff": (f"Pompa hidup; SPP (dinormalisasi ke flow, SPP ∝ Q^1,8) naik ≥ {p['spp_rise_pct']:g}% dan ≥ {p['spp_rise_psi']:g} psi dari {base}.",
                    "ADVISORY; WARNING bila torque juga > 1,2 × baseline. Lonjakan berpola motor stall (≥ ½ ambang stall, WOB jatuh di dasar; ≤ 10 mnt) tidak dihitung."),
        "motor_stall": (f"Pompa hidup ≥ 3 mnt, flow stabil (±5%); SPP (dinormalisasi ke flow) ≥ {p['stall_spp_psi']:g} psi di atas median "
                        f"{p['stall_base_min']:g} mnt sebelumnya; bit ≤ {p['stall_offbottom_ft']:g} ft dari dasar dengan WOB ≥ {p['stall_wob_klb']:g} klb "
                        f"sebelumnya, lalu WOB < {p['stall_wob_drop']:g} × sebelumnya atau bit terangkat.",
                        f"ADVISORY; WARNING bila ≥ {p['stall_repeat_n']:g} stall dalam 60 mnt (BHA hanging / weight transfer)."),
        "hanging": (f"Slide di dasar (pompa hidup, RPM < 15, bit ≤ 5 ft dari dasar) ≥ {p['hang_slide_frac']:.0%} dari {p['hang_window_min']:g} mnt terakhir; "
                    f"median WOB permukaan ≥ {p['hang_wob_klb']:g} klb; lubang maju ≤ {p['hang_rop_fth']:g} ft/jam dalam jendela itu. "
                    "Tidak butuh lonjakan SPP (beda dengan motor stall).",
                    f"ADVISORY; WARNING bila ≥ 75% dari {p['hang_warn_h']:g} jam terakhir hanging, atau ≥ 75% dari 60 mnt terakhir dengan kemajuan < {p['hang_rot_ratio']:g} × ROP rotate (median 12 jam)."),
        "torque": (f"RPM > 5; torque > median + {p['torque_k']:g} × MAD dan ≥ {p['torque_rise_kftlb']:g} kft·lb di atas median ({base}), "
                   "atau RPM tiba-tiba turun < 30% (stall).",
                   "ADVISORY; WARNING bila stall."),
        "overpull": (f"Pipa bergerak naik; hookload ≥ {p['overpull_klb']:g} klb di atas pick-up baseline ({2 * b} mnt) "
                     "pada mode yang sama (berputar / tanpa putaran).",
                     f"ADVISORY; WARNING bila ≥ {2 * p['overpull_klb']:g} klb."),
        "tag": (f"Pipa bergerak turun, bit > 2 ft dari dasar; WOB naik ≥ {p['tag_wob_klb']:g} klb dari {base}. "
                "Wajar saat clean-out / reaming / tag TOC.", "ADVISORY."),
        "ecdv_spike": (f"Pompa hidup ≥ {p['ecdv_ignore_after_pumps_min']:g} mnt; ECD ⓥ naik ≥ {p['ecdv_rise_ppg']:g} ppg dalam "
                       f"{p['ecdv_window_min']:g} mnt pada flow (±5%), RPM, dan MW yang sama.",
                       f"ADVISORY; WARNING bila ≥ {2 * p['ecdv_rise_ppg']:g} ppg."),
        "residual": (f"Pompa hidup; ECD terukur − ECD ⓥ ≥ {p['residual_ppg']:g} ppg (median 5 mnt). Hanya bila ada PWD.", "ADVISORY."),
        "loss": (f"Pompa hidup, flow stabil (±5%); flow out turun ≥ {p['loss_flowout_drop_pct']:g}% (dan ≥ {p['flowout_min_change_pct']:g} poin, "
                 f"baseline ≥ {p['flowout_min_base_pct']:g}%) atau pit (median {p.get('pit_smooth_min', 10):g} mnt, dikoreksi volume lubang yang dibor) "
                 f"turun ≥ {p['pit_change_bbl']:g} bbl dalam 10 mnt.",
                 f"ADVISORY; WARNING bila flow out dan pit turun bersamaan, atau ECD terukur < MW − {p['ecd_below_mw_ppg']:g} ppg."),
        "influx": (f"Pompa hidup, flow stabil; flow out naik ≥ {p['loss_flowout_drop_pct']:g}% DAN pit naik ≥ {p['pit_change_bbl']:g} bbl dalam 10 mnt.",
                   "CRITICAL."),
        "differential": (f"Pipa diam ≥ {p['stationary_min']:g} mnt dengan bit > 2 ft dari dasar.", "ADVISORY."),
        "static_mw": ("Pompa mati; MW < max(PP, SFG) terburuk di open hole (margin statis < 0). Butuh PPFG.", "WARNING."),
    }
    return [{"detector": k, "label": LABELS[k], "rule": r, "level": lv, "rec": RECS[k]} for k, (r, lv) in rows.items()]



def episodes(df: pd.DataFrame, fl: dict, p: dict) -> list[dict]:
    out = []
    gap = pd.Timedelta(minutes=2)
    mind = pd.Timedelta(minutes=p["min_duration_min"])
    md = _col(df, "bit_depth")
    st = _col(df, "state")
    for key, (mask, lvl, val, base) in fl.items():
        mask = mask.fillna(False).astype(bool)
        if not mask.any():
            continue
        idx = df.index[mask.to_numpy()]
        start = prev = idx[0]
        groups = []
        for t in idx[1:]:
            if t - prev > gap:
                groups.append((start, prev))
                start = t
            prev = t
        groups.append((start, prev))
        for a, b in groups:
            seg = slice(a, b)
            if (b - a) < mind and key not in ("tag", "influx", "loss", "motor_stall") and not (key == "overpull" and p.get("_pulls")):
                continue
            levels = lvl.loc[seg][mask.loc[seg]]
            level = max(levels, key=lambda x: LEVEL_W.get(x, 0)) if len(levels) else "ADVISORY"
            v = val.loc[seg]
            peak = v.max() if key not in ("static_mw",) else v.min()
            out.append({
                "detector": key, "label": LABELS[key], "level": level,
                "start": a.isoformat(), "end": b.isoformat(),
                "md": None if pd.isna(md.loc[a]) else float(md.loc[a]),
                "value": None if pd.isna(peak) else float(peak),
                "baseline": None if pd.isna(base.loc[a]) else float(base.loc[a]),
                "state": None if pd.isna(st.loc[a]) else str(st.loc[a]),
                "rec": RECS[key],
                **(loss_note(df, a, b) if key == "loss" else {}),
                **(_po_note(df, seg, p["po_transmission"]) if key == "packoff" else {}),
                "facts": evidence.facts_for(key, df, fl, a, b),
            })
    out.sort(key=lambda d: d["start"])
    for d in out:
        d["repeat"] = evidence.repeats(out, d)
        d["summary"] = evidence.summary(d["facts"], d["repeat"])
    return out


def risk_score(df: pd.DataFrame, fl: dict) -> pd.Series:
    """1 − Π(1 − w_i·aktif_i), dengan peluruhan 30 mnt setelah indikator padam."""
    decay = _n(df, 30)
    acc = pd.Series(1.0, index=df.index)
    for mask, lvl, _, _ in fl.values():
        w = lvl.map(LEVEL_W).fillna(0.3) * mask.fillna(False).astype(float)
        w = w.rolling(decay, min_periods=1).max() * 0.85 + w * 0.15
        acc = acc * (1 - w.clip(0, 0.95))
    return (1 - acc).clip(0, 1)


def pulls_flag(df: pd.DataFrame, pulls: list[dict], p: dict) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """Overpull dari data 2 detik per tarikan (anomaly.pulls) dipetakan ke bucket df tempat puncaknya terjadi."""
    mask = pd.Series(False, index=df.index)
    lvl = pd.Series("ADVISORY", index=df.index, dtype=object)
    val = pd.Series(np.nan, index=df.index)
    base = pd.Series(np.nan, index=df.index)
    if len(df.index):
        for e in pulls:
            if e.get("detector") != "overpull":
                continue
            t = pd.Timestamp(e["start"])
            i = df.index.searchsorted(t, side="right") - 1
            if i < 0:
                continue
            k = df.index[i]
            amt = e["value"] - e["baseline"]
            if not mask.loc[k] or amt > val.loc[k] - base.loc[k]:
                mask.loc[k], val.loc[k], base.loc[k] = True, e["value"], e["baseline"]
                lvl.loc[k] = "WARNING" if amt >= 2 * p["overpull_klb"] else "ADVISORY"
    return mask, lvl, val, base


def run(df: pd.DataFrame, params: dict | None = None, pulls: list[dict] | None = None) -> dict:
    """pulls: overpull per tarikan dari data 2 detik (klien 19 Des). Bila diberikan, menggantikan overpull per bucket
    (bucket ≥ 30 detik mencampur waktu di slips dengan menarik → pick-up "normal" terlalu rendah, overpull palsu)."""
    p = {**DEFAULTS, **(params or {}), "_pulls": pulls is not None}
    if df.empty:
        return {"detections": [], "score": pd.Series(dtype=float)}
    fl = flags(df, p)
    if pulls is not None:
        fl["overpull"] = pulls_flag(df, pulls, p)
    po = packoff_potential(df, fl, p["po_transmission"])
    df = df.assign(spp_excess=po["spp_excess"], ecd_po=po["ecd_po"], ecd_po_hi=po["ecd_po_hi"])
    return {"detections": episodes(df, fl, p), "score": risk_score(df, fl), "flags": fl, "packoff_potential": po}
