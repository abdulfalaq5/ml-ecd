"""Casing Alert Map: alert persiapan RIH casing dari data pengeboran section yang sudah dibor.

Klien 9–10 Des: pengganti Studi Kasus Rathole. Format tool HTML RTO hanya referensi; yang dipakai adalah data yang
kita punya saat drilling: profil PPFG (wellbore stability), survey (dogleg, inklinasi), ECD terukur, kejadian saat bor,
dan GR / caliper bila ada. Tidak dibatasi 4 zona; formasi keras (ROP lambat) hanya informasi, bukan bahaya.
Setiap alert = interval kedalaman + level + bukti dari data + rekomendasi otomatis (bisa diedit sebelum dikirim).

Aturan (ambang di DEFAULTS, bisa diubah per analisa), open hole = shoe casing terakhir → TD:
  collapse   SFG > MW − margin                          → tight hole / cavings
  diff       ΔP = 0,052·(MW − PP)·TVD > dp_limit psi     → differential sticking (depleted sand)
  loss       FG − MW < loss_margin ppg (statis)          → loss karena surge saat RIH / break circulation
  ecd_fg     ECD terukur saat bor − FG > −ecd_fg_margin  → margin dinamis kecil saat bor
  dls        DLS survey ≥ dls_adv (WARNING ≥ dls_warn)    → drag / set-down di dogleg
  hole       pack-off / overpull / torque saat bor (≥ 3 indikasi berdekatan, atau satu CRITICAL; tag saat bor diabaikan)
  wiper      overpull / set-down ≥ wiper_klb setelah TD (wiper trip / POOH)
  washout / undergauge dari caliper (bila OH log di-upload)
Hasil adalah usulan untuk ditinjau RTO, bukan keputusan operasi.
"""
from __future__ import annotations

import math
import re
from datetime import datetime

from ..anomaly.pulls import trip_pulls  # noqa: F401  (dipakai router casing: cm.trip_pulls)
import numpy as np
import pandas as pd

DEFAULTS = {
    "sand_gr": 75.0, "shale_gr": 105.0,          # API
    "ug_margin": 0.1, "wo_margin": 1.0,          # in, terhadap bit
    "invalid_cal": 6.0,                          # in; caliper ≤ ini = pad tertutup / tidak valid
    "slow_rop": 40.0,                            # ft/jam (garis info di track ROP, bukan alert)
    "dp_limit": 1000.0,                          # psi overbalance → differential sticking
    "collapse_margin": 0.0,                      # ppg; SFG > MW − margin
    "loss_margin": 1.5,                          # ppg; FG − MW < margin (statis)
    "ecd_fg_margin": 0.5,                        # ppg; FG − ECD terukur saat bor < margin
    "dls_adv": 3.0, "dls_warn": 5.0,             # °/100 ft
    "wiper_klb": 10.0, "wiper_warn_klb": 20.0,   # klb overpull / set-down setelah TD (ADVISORY / WARNING); klien 19 Des: = detektor (10, WARNING 2×)
    "held_h": 2.0, "held_ft": 40.0,              # klien 19 Des: casing tertahan ≥ 2 jam dalam rentang 40 ft (bukan di TD)
    "spp_limit": 1200.0,                         # klien 19 Des: batas SPP rig saat washdown casing (psi)
    "pump_fg_margin": 0.2, "pump_min_gpm": 150.0,  # ppg di bawah FG min; flow aman maks < ini = jendela sempit (WARNING)
    "pump_q1": 300.0, "pump_q2": 400.0, "pump_q3": 600.0,  # klien 19 Des: profil ECD washdown pada flow ini (0 = tidak digambar)
    "hole_min_n": 3,                             # indikasi pack-off / torque / overpull berdekatan (atau satu CRITICAL)
    "cluster_gap": 150.0, "min_zone": 30.0,      # ft
    "break_circ_ft": 1000.0,                     # jarak usulan break circulation
    "show_top": 8,                               # alert prioritas yang tampil di peta & PowerPoint (klien 16 Des); sisanya bisa dibuka
    "dls_smooth_ft": 200.0,                      # jendela garis DLS halus (ft MD)
    # saringan pack-off di peta (klien 17 Des: KOTABATAK 78 pack-off, kebanyakan bukan pack-off): detektor tetap sama,
    # di sini yang tersaring tidak dijadikan alert dan disembunyikan dari track (bisa ditampilkan)
    "po_min_flow_frac": 0.8,                     # flow < 80 % flow baseline = pompa belum penuh (staging setelah sambungan)
    # saat bor (DRILL_ROT/SLIDE): kenaikan SPP < x % = tekanan motor saat bit di dasar. 0 = mati (klien 17 Des: ambang
    # pack-off ≥ 300 psi di Pengaturan sudah menyaring; saringan ini membuang pack-off 4.504 ft yang lolos 300 psi)
    "po_onbottom_pct": 0.0,
    # surge / swab (klien 19 Des): kecepatan puncak maksimum (ft/menit) di bawah ambang → alert
    "surge_adv_fpm": 60.0, "surge_warn_fpm": 30.0,
    "swab_adv_fpm": 60.0, "swab_warn_fpm": 30.0,
    "joint_ft": 40.0, "stand_ft": 62.0,         # casing single; stand DP PHR (double)
    # analisa POOH setelah TD (klien 19 Des): kecepatan per stand vs batas swab, hole fill dari trip tank
    "fill_block": 5,                            # stand per blok hitungan hole fill
    "fill_short_ratio": 0.7,                    # isi aktual < x × perpindahan baja → indikasi swab / influx
    "fill_min_bbl": 0.5,                        # blok dengan perpindahan baja < ini tidak dinilai
    "fill_rel_ratio": 0.4,                      # isi < x × median isi trip itu (pipa basah) → ADVISORY
    "pipe_ppf": 0.0,                            # berat DP (lb/ft); 0 = dari OD string (tabel)
}
DP_PPF = {2.875: 10.4, 3.5: 13.3, 4.0: 14.0, 4.5: 16.6, 5.0: 19.5, 5.5: 21.9}   # DP + tool joint ±7 % (lihat pooh_check)
TYPES = {   # judul default, warna
    "collapse": ("Shale collapse / tight hole", "8A6D3B"),
    "diff": ("Depleted sand: differential sticking", "D9822B"),
    "loss": ("Loss risk: FG rendah", "C62828"),
    "ecd_fg": ("ECD saat bor dekat FG", "E53935"),
    "dls": ("Dogleg tinggi", "2E75B6"),
    "hole": ("Masalah lubang saat bor", "1AA39A"),
    "wiper": ("Tight spot saat wiper trip", "6A1B9A"),
    "washout": ("Washout", "5B7A99"),
    "casing_rih": ("Set-down saat RIH casing", "455A64"),
    "casing_held": ("Casing tertahan / dikerja lama", "37474F"),
    "undergauge": ("Undergauge", "7E57C2"),
    "surge": ("Surge: batasi kecepatan RIH casing", "AD1457"),
    "pooh_fast": ("POOH lebih cepat dari batas swab", "00838F"),
    "rih_fast": ("RIH casing lebih cepat dari batas surge", "AD1457"),
    "pump_window": ("Jendela pompa sempit (washdown casing)", "E65100"),
    "swab_fill": ("Hole fill kurang saat POOH (swab / influx)", "B71C1C"),
    "swab": ("Swab: batasi kecepatan POOH", "00838F"),
}
REC = {
    "collapse": "RIH casing pelan di interval ini. Bila set-down > 15–20 klb jangan dipaksa: angkat, break circulation bertahap, coba lagi; siapkan opsi washdown. Pertimbangkan MW / sirkulasi conditioning sebelum POOH bila cavings banyak.",
    "diff": "Jaga casing tetap bergerak di interval ini: jangan berhenti lama, fill-up atau break circulation di sini (lakukan di atas {top} ft). Siapkan spotting fluid / rencana jar bila sticking.",
    "loss": "Batasi kecepatan RIH di interval ini (surge). Break circulation dengan pompa dinaikkan bertahap; pantau return dan pit volume.",
    "ecd_fg": "Margin ECD ke FG saat bor kecil: surge saat RIH + sirkulasi bisa melewati FG. RIH lebih pelan, mulai pompa pelan setelah fill-up, rate sirkulasi ≤ rate saat bor.",
    "dls": "Casing kaku melewati dogleg: kurangi kecepatan RIH, pantau set-down / hookload; pertimbangkan centralizer dan reamer shoe; jangan paksa bila tertahan.",
    "hole_packoff": "Indikasi pack-off saat bor: pastikan hole cleaning (sirkulasi sampai shaker bersih) sebelum POOH; saat RIH casing break circulation di atas interval ini.",
    "hole_tight": "Overpull / tag saat bor: wiper / ream interval ini sebelum POOH untuk casing; RIH casing pelan, siap washdown.",
    "hole_torque": "Torque tinggi saat bor (ledges / tight): perhatikan set-down saat RIH casing; wiper / ream bila perlu.",
    "wiper": "Tight spot saat wiper trip: ream / back-ream sampai bebas sebelum POOH, atau wiper ulang; RIH casing pelan di interval ini, siap washdown.",
    "washout": "Lubang membesar: ledges mungkin; RIH pelan melewati batas washout, jangan putar paksa. Perhitungkan volume semen tambahan.",
    "undergauge": "Lubang menyempit: tight spot / differential sticking; ream sebelum running casing, jaga casing bergerak.",
    "pump_window": "Washdown di interval ini dengan flow ≤ batas aman di track Jendela pompa (bukan hanya batas SPP rig): naikkan flow bertahap dari rendah, pantau SPP dan return; bila SPP naik tanpa kenaikan flow (restriksi / pack-off) turunkan flow, jangan dipaksa. Di zona FG rendah utamakan reciprocate / rotasi casing dibanding menaikkan flow.",
    "rih_fast": "Joint casing di interval ini turun lebih cepat dari batas surge model: perlambat RIH (≤ garis magenta di track Kec. maks), terutama di open hole dekat TD dan di zona FG rendah; pantau return / pit volume untuk tanda loss.",
    "pooh_fast": "Stand POOH di interval ini lebih cepat dari batas swab model: perlambat tarikan (≤ batas di track Kec. maks), pantau trip tank tiap stand; untuk trip berikutnya pump out bila perlu.",
    "swab_fill": "Hole fill lebih kecil dari perpindahan baja: indikasi swab / influx. Flow check; bila flow, tutup sumur sesuai prosedur well control. Bila statis, RIH kembali ke dasar, sirkulasi bottoms-up, lalu POOH lebih pelan / pump out di interval ini.",
    "surge": "RIH casing di interval ini ≤ {v} ft/menit puncak (rata-rata ±{s} detik per joint {L} ft): lepas slips dan mulai gerak pelan, jangan rem mendadak; fill-up rutin, break circulation dengan pompa dinaikkan bertahap; pantau return dan pit volume.",
    "swab": "POOH di interval ini ≤ {v} ft/menit puncak (rata-rata ±{s} detik per stand {L} ft); pantau trip tank / hole fill tiap stand, flow check bila fill kurang; pompa keluar (pump out) bila swab berulang.",
    "casing_held": "Casing lama tertahan di interval ini: jangan melebihi batas tarik / set-down string casing; usahakan casing tetap bergerak (differential sticking bila ada sand depleted); naikkan pompa bertahap (surge / loss); evaluasi kondisi lubang (collapse, ledge, dogleg) dan opsi washdown / rotasi sesuai prosedur sebelum melanjutkan.",
    "casing_rih": "Tercatat saat RIH casing: bandingkan dengan alert lain di kedalaman ini; untuk run berikutnya kurangi kecepatan di interval ini, siapkan washdown / rotasi casing bila prosedur mengizinkan.",
}
TITLE_EN = {   # klien 17 Des: isi alert bisa bahasa Inggris (lang="en")
    "Shale collapse / tight hole": "Shale collapse / tight hole", "Depleted sand: differential sticking": "Depleted sand: differential sticking",
    "Loss risk: FG rendah": "Loss risk: low FG", "ECD saat bor dekat FG": "Drilling ECD close to FG", "Dogleg tinggi": "High dogleg",
    "Masalah lubang saat bor": "Hole problems while drilling", "Tight spot saat wiper trip": "Tight spot on wiper trip",
    "Washout": "Washout", "Undergauge": "Undergauge", "Pack-off / hole cleaning": "Pack-off / hole cleaning",
    "Torque tinggi saat bor": "High torque while drilling", "Tight spot saat bor": "Tight spot while drilling",
    "Washed-out shale": "Washed-out shale", "Undergauge sands": "Undergauge sands", "Set-down saat RIH casing": "Set-down while running casing",
    "Casing tertahan / dikerja lama": "Casing held / worked for a long time",
    "Surge: batasi kecepatan RIH casing": "Surge: limit casing running speed",
    "POOH lebih cepat dari batas swab": "POOH faster than swab limit",
    "RIH casing lebih cepat dari batas surge": "Casing run faster than surge limit", "Jendela pompa sempit (washdown casing)": "Narrow pump window (casing washdown)", "Hole fill kurang saat POOH (swab / influx)": "Short hole fill on POOH (swab / influx)", "Swab: batasi kecepatan POOH": "Swab: limit POOH speed",
}
REC_EN = {
    "collapse": "Run casing slowly through this interval. If set-down exceeds 15–20 klb do not force it: pick up, break circulation in stages and retry; have a washdown option ready. Consider raising MW / conditioning circulation before POOH if cavings are heavy.",
    "diff": "Keep the casing moving through this interval: no long stops, fill-up or break circulation here (do it above {top} ft). Have spotting fluid / a jarring plan ready in case of sticking.",
    "loss": "Limit running speed through this interval (surge). Break circulation by raising pump rate in stages; watch returns and pit volume.",
    "ecd_fg": "Small ECD-to-FG margin while drilling: surge while running casing plus circulation may exceed FG. Run slower, start pumps slowly after fill-up, keep circulating rate ≤ drilling rate.",
    "dls": "Stiff casing through a dogleg: reduce running speed, watch set-down / hookload; consider centralizers and a reamer shoe; do not force it if it hangs up.",
    "hole_packoff": "Pack-off indications while drilling: make sure the hole is clean (circulate until shakers are clean) before POOH; when running casing, break circulation above this interval.",
    "hole_tight": "Overpull / tag while drilling: wipe / ream this interval before POOH for casing; run casing slowly, be ready to wash down.",
    "hole_torque": "High torque while drilling (ledges / tight hole): watch for set-down while running casing; wipe / ream if needed.",
    "wiper": "Tight spot on wiper trip: ream / back-ream until free before POOH, or repeat the wiper trip; run casing slowly through this interval, be ready to wash down.",
    "washout": "Enlarged hole: ledges likely; run slowly past the washout boundaries, do not force rotation. Allow for extra cement volume.",
    "undergauge": "Undergauge hole: tight spot / differential sticking; ream before running casing, keep the casing moving.",
    "pump_window": "Wash down through this interval at flow ≤ the safe limit in the Pump window track (not just the rig SPP limit): stage the flow up from low, watch SPP and returns; if SPP rises without more flow (restriction / pack-off) reduce flow, do not force it. In low-FG zones prefer reciprocating / rotating the casing over raising flow.",
    "rih_fast": "Casing joints in this interval were run faster than the model surge limit: run slower (≤ the magenta line in the Max speed track), especially in open hole near TD and in low-FG zones; watch returns / pit volume for losses.",
    "pooh_fast": "POOH stands in this interval were faster than the model swab limit: pull slower (≤ the limit in the Max speed track), watch the trip tank every stand; pump out on the next trip if needed.",
    "swab_fill": "Hole fill smaller than steel displacement: possible swab / influx. Flow check; if flowing, shut in per well-control procedure. If static, run back to bottom, circulate bottoms-up, then POOH slower / pump out through this interval.",
    "surge": "Run casing through this interval at ≤ {v} ft/min peak (average ±{s} s per {L} ft joint): release slips and start slowly, do not brake abruptly; fill up regularly, break circulation by raising pump rate in stages; watch returns and pit volume.",
    "swab": "POOH through this interval at ≤ {v} ft/min peak (average ±{s} s per {L} ft stand); watch the trip tank / hole fill every stand, flow check if fill is short; pump out if swabbing repeats.",
    "casing_held": "Casing held for a long time in this interval: stay within the casing string pull / set-down limits; keep the casing moving (differential sticking where sands are depleted); bring pumps up in steps (surge / loss); assess hole condition (collapse, ledge, dogleg) and washdown / rotation options per procedure before continuing.",
    "casing_rih": "Recorded while running casing: compare with other alerts at this depth; on the next run slow down through this interval and have washdown / casing rotation ready if the procedure allows.",
}
LEVEL_W = {"WARNING": 2, "ADVISORY": 1}
# bobot jenis untuk urutan prioritas: batas tekanan (kick / loss / collapse / sticking) di atas kejadian & geometri
TYPE_W = {"swab_fill": 6, "pooh_fast": 4, "surge": 5, "swab": 5, "casing_rih": 3, "casing_held": 5, "rih_fast": 5, "pump_window": 5, "collapse": 5, "loss": 5, "ecd_fg": 5, "diff": 4, "wiper": 4, "undergauge": 4, "hole": 3, "dls": 2, "washout": 2}
MAX_ALERTS = 40
HOLE_DETECTORS = ("packoff", "torque", "overpull", "tag")   # ditampilkan di track
HOLE_ALERT = ("packoff", "torque", "overpull")              # dasar alert: tag saat bor kebanyakan bit kembali ke dasar (normal)
EVENT_EN = {"SPP naik di flow sama (indikasi pack-off)": "SPP rise at same flow (pack-off)", "Torque spike / stall": "Torque spike / stall",
            "Overpull P/U": "Overpull P/U", "Tag / set-down": "Tag / set-down"}
GR_PREFS = ["GGCE", "GRGC", "GR", "GRC", "GRD", "GAPI", "SGR", "CGR", "HGR", "ECGR", "GR_EDTC", "GRS"]
CAL_PREFS = ["CLDC", "CALI", "CAL", "HCAL", "C1", "CALX", "DCAL", "CALS", "LCAL", "CAL1", "CALIPER"]
# resistivity paling dalam dulu (info litologi/fluida di track; tidak membuat alert)
RES_PREFS = ["HLLD", "LLD", "RLA5", "AT90", "AHT90", "AF90", "ILD", "RT", "RDEP", "RESD", "P40H", "P40L", "A40H", "P28H", "P16H", "HART"]
CASING_FOR_HOLE = {26.0: '20"', 17.5: '13-3/8"', 12.25: '9-5/8"', 8.5: '7"', 6.125: '4-1/2"'}


def _f(v, nd=1):
    return None if v is None or (isinstance(v, float) and not math.isfinite(v)) or pd.isna(v) else round(float(v), nd)


# ---------------------------------------------------------------- trajectory
def trajectory(sv: pd.DataFrame, vs_az: float | None = None) -> tuple[pd.DataFrame, float]:
    """Minimum curvature dengan N/E/VS (untuk skema sumur). VS azimuth default = arah ke stasiun terakhir."""
    sv = sv.dropna(subset=["md", "inc", "azi"]).sort_values("md").drop_duplicates("md")
    if sv.empty:
        return pd.DataFrame(columns=["md", "tvd", "inc", "vs"]), 0.0
    if sv["md"].iloc[0] > 0:
        sv = pd.concat([pd.DataFrame([{"md": 0.0, "inc": 0.0, "azi": 0.0}]), sv], ignore_index=True)
    md, inc, azi = (np.radians(sv[c].to_numpy(float)) if c != "md" else sv[c].to_numpy(float) for c in ("md", "inc", "azi"))
    i1, i2, a1, a2 = inc[:-1], inc[1:], azi[:-1], azi[1:]
    cb = np.cos(i2 - i1) - np.sin(i1) * np.sin(i2) * (1 - np.cos(a2 - a1))
    beta = np.arccos(np.clip(cb, -1, 1))
    rf = np.where(beta > 1e-9, 2 / np.where(beta > 1e-9, beta, 1) * np.tan(beta / 2), 1.0)
    dm = np.diff(md) / 2 * rf
    n = np.concatenate([[0], np.cumsum(dm * (np.sin(i1) * np.cos(a1) + np.sin(i2) * np.cos(a2)))])
    e = np.concatenate([[0], np.cumsum(dm * (np.sin(i1) * np.sin(a1) + np.sin(i2) * np.sin(a2)))])
    tvd = np.concatenate([[0], np.cumsum(dm * (np.cos(i1) + np.cos(i2)))])
    if vs_az is None or not math.isfinite(vs_az):
        vs_az = (math.degrees(math.atan2(e[-1], n[-1])) + 360) % 360 if abs(n[-1]) + abs(e[-1]) > 1 else 0.0
    vs = n * math.cos(math.radians(vs_az)) + e * math.sin(math.radians(vs_az))
    return pd.DataFrame({"md": md, "tvd": tvd, "inc": np.degrees(inc), "vs": vs}), vs_az


# ---------------------------------------------------------------- OH log
def _by_text(curves, words: tuple[str, ...], units: tuple[str, ...], skip: tuple[str, ...] = ()) -> str | None:
    """Mnemonic di luar daftar: cocokkan dari keterangan kurva (mis. "HSGRD .GAPI : Gamma Ray") + satuannya bila ada."""
    for c in curves[1:]:
        txt, u = f"{c.mnem} {c.desc or ''}".upper(), (c.unit or "").upper().replace(".", "").replace("-", "")
        if any(w in txt for w in words) and not any(w in txt for w in skip) and (not u or any(u.startswith(x) for x in units)):
            return c.mnem.upper()
    return None


# Rec 08 Navita (log realtime berbasis waktu, klien 19 Des BDSI 60 / BEKA 00257): kurva → kolom kedalaman sensornya
RT_CURVES = {"gr": (("MG1C", "GR", "MG2C"), ("DG1M",)), "res": (("A40H", "MR2", "A16H", "MR1"), ("DR2M", "DR1M")),
             "cal": (("MCLP",), ("DCLM",))}
RT_GR_OFFSET_FT = 45.0     # GR realtime vs GR memory EcoScope BEKA 00257 8,5": korelasi terbaik di bit − 45 ft


def _time_log(pt, offset_ft: float | None) -> dict:
    """Log realtime per waktu → per kedalaman. Kedalaman sensor = kolom kedalaman sensornya (DG1M, DR2M, DCLM) bila
    terisi; bila kosong = bit depth − offset sensor, hanya saat bit di dasar (bor). Nilai di kedalaman sama dirata-rata."""
    from ..ingest.parser import _to_num   # noqa: PLC0415
    raw = pt.raw
    col = {c.mnem.upper(): n for c, n in zip(pt.curves, raw.columns)}
    num = lambda m: _to_num(raw[col[m]]) if m in col else pd.Series(np.nan, index=raw.index)   # noqa: E731
    hole, bit = num("DMEA"), num("DBTM")
    if bit.notna().sum() == 0:
        raise ValueError("Log realtime tanpa bit depth (DBTM): tidak bisa dipetakan ke kedalaman")
    off = float(offset_ft if offset_ft is not None else RT_GR_OFFSET_FT)
    onb = (hole - bit).abs() < 5
    parts, used, est = [], {}, False
    for key, (mn, dcols) in RT_CURVES.items():
        m = next((x for x in mn if x in col and num(x).notna().sum() >= 10), None)
        if m is None:
            continue
        v = num(m)
        dc = next((x for x in dcols if x in col and num(x).notna().sum() >= 10), None)
        if dc:
            d = num(dc)
        else:
            d, est = (bit - off).where(onb), True
        x = pd.DataFrame({"md": d, key: v}).dropna()
        if key == "gr":
            x = x[x["gr"] > 1]                     # 0 = sensor belum kirim
        if key == "cal":
            unit = next(((c.unit or "").upper() for c in pt.curves if c.mnem.upper() == m), "")
            x["cal"] = x["cal"] / 25.4 if unit == "MM" else x["cal"]
        if len(x):
            parts.append(x.assign(md=(x["md"] * 2).round() / 2).groupby("md").mean())
            used[key] = m
    if not parts or "gr" not in used and "cal" not in used:
        raise ValueError("Log realtime tanpa nilai GR / caliper (semua kanal kosong)")
    df = pd.concat(parts, axis=1).reset_index()
    for k in ("gr", "cal", "res"):
        if k not in df:
            df[k] = np.nan
    df["res"] = df["res"].where(df["res"] > 0).clip(0.1, 10000)
    df = df[df["md"] > 0].sort_values("md")
    return {"md": [round(x, 1) for x in df["md"]], "gr": [_f(x, 1) for x in df["gr"]], "cal": [_f(x, 2) for x in df["cal"]],
            "res": [_f(x, 2) for x in df["res"]], "gr_curve": used.get("gr"), "cal_curve": used.get("cal"), "res_curve": used.get("res"),
            "md_min": float(df["md"].min()), "md_max": float(df["md"].max()), "source": "realtime",
            "offset_ft": off if est else None}


def parse_oh_logs(content: bytes, filename: str, offset_ft: float | None = None) -> list[tuple[str, dict]]:
    """Satu file log (.las .asc .txt .csv .xlsx) atau .zip berisi beberapa log → [(nama file, data)]. File di dalam zip
    yang bukan log GR / caliper dilewati; bila tidak ada satu pun yang terbaca, alasannya dilempar."""
    from ..ingest.parser import iter_files   # noqa: PLC0415
    out, errs = [], []
    for name, data in iter_files(filename, content):
        try:
            out.append((name, parse_oh_log(data, name, offset_ft)))
        except Exception as e:  # noqa: BLE001
            errs.append(f"{name}: {e}")
    if not out:
        raise ValueError("; ".join(errs[:3]) or "Tidak ada file log di dalam zip")
    return out


DEPTH_COL = re.compile(r"^(DEPT|DEPTH|MD|MEASURED DEPTH|TDEP)\b", re.I)


def _ascii_table(content: bytes) -> bytes:
    """ASCII bebas → judul kolom di baris pertama: baris keterangan di atasnya dibuang, spasi pemisah dijadikan tab."""
    lines = content.decode("utf-8-sig", errors="replace").splitlines()
    for i, ln in enumerate(lines[:200]):
        if not any(c in ln for c in ",;\t"):
            ln = re.sub(r"\s+(?=[(\[])", "", ln.strip().lstrip("#~").strip())      # "DEPT (ft)" = satu judul
            cells = ln.split()
        else:
            cells = [c.strip().strip('"') for c in re.split(r"[,;\t]", ln.lstrip("#"))]
        if len(cells) > 1 and any(DEPTH_COL.match(c) for c in cells):
            body = lines[i + 1:]
            if not any(c in lines[i] for c in ",;\t"):
                return "\n".join(["\t".join(cells)] + ["\t".join(x.split()) for x in body if x.strip()]).encode()
            return "\n".join([lines[i].lstrip("#")] + [x for x in body if x.strip()]).encode()
    return content


def parse_oh_log(content: bytes, filename: str, offset_ft: float | None = None) -> dict:
    """Log wireline / LWD (LAS, atau ASCII berkolom .asc/.txt/.csv/.xlsx): kolom depth + GR + caliper + resistivity.
    Kurva dikenali dari namanya, lalu dari keterangannya. Depth meter dikonversi ke ft. Disimpan per 0,5 ft."""
    from ..ingest.parser import parse_bytes, parse_las, _to_num   # noqa: PLC0415
    if re.search(rb"(?im)^\s*WRAP\s*\.\s*YES", content[:5000]):
        raise ValueError("LAS format WRAP YES belum didukung: export ulang dengan WRAP NO")
    las = re.search(rb"(?im)^\s*~A", content) and re.search(rb"(?im)^\s*~C", content)
    if las:
        pt = parse_las(content, filename)
        if pt.basis == "time":                     # Rec 08 Navita: log realtime per waktu
            return _time_log(pt, offset_ft)
    else:
        excel = filename.lower().endswith((".xlsx", ".xlsm", ".xls"))
        pt = parse_bytes(filename, content if excel else _ascii_table(content))
        for c in pt.curves:                            # "GR (gAPI)" → GR, satuan gAPI
            m = re.match(r"^(.*?)\s*[(\[]([^)\]]*)[)\]]\s*$", c.mnem)
            if m and m[1]:
                c.mnem, c.unit = m[1], c.unit or m[2]
    raw = pt.raw
    names = {c.mnem.upper(): n for c, n in zip(pt.curves, raw.columns)}
    units = {c.mnem.upper(): (c.unit or "").upper() for c in pt.curves}
    dname = pt.curves[0].mnem.upper()
    if not las:                                       # ASCII bebas: kolom depth tidak selalu pertama, satuan bisa di judul
        dname = next((m for m in names if DEPTH_COL.match(m)), None)
        if dname is None:
            raise ValueError(f"Kolom depth (DEPT / DEPTH / MD) tidak ada. Kolom di file: {', '.join(names)}")
    # mnemonic bersufiks alat/vendor (EcoScope: P40H_ECO, A16H_ECO) ikut dikenali; urutan daftar tetap prioritas
    pick = lambda prefs: next((p for p in prefs if p in names), None) or next((m for p in prefs for m in names if m.startswith(p + "_")), None)
    gr, cal = pick(GR_PREFS), pick(CAL_PREFS)
    if cal is None:
        cal = next((m for m in names if m.startswith("CAL") or m.startswith("HCAL")), None)
    if cal is None:
        cal = _by_text(pt.curves, ("CALIPER", "HOLE DIAMETER"), ("IN", "MM", "CM"), ("VOLUME", "BIT SIZE"))
    if gr is None:
        gr = next((m for m in names if "GR" in m), None) or _by_text(pt.curves, ("GAMMA",), ("GAPI", "API"))
    res = pick(RES_PREFS) or _by_text(pt.curves, ("RESISTIVITY",), ("OHM",))
    if cal is None and gr is None:
        raise ValueError(f"Tidak ada kurva GR / caliper. Kurva di file: {', '.join(names)}")
    d = _to_num(raw[names[dname]])
    if units.get(dname, "") in ("M", "METER", "METERS", "METRE", "METRES", "MTR"):
        d = d * 3.28084
    df = pd.DataFrame({"md": d, "gr": _to_num(raw[names[gr]]) if gr else np.nan,
                       "cal": _to_num(raw[names[cal]]) if cal else np.nan,
                       "res": _to_num(raw[names[res]]) if res else np.nan}).dropna(subset=["md"])
    # klien 19 Des: semua kurva resistivity (ARC / EcoScope: P16H…P40H phase, A16H…A40H attenuation) untuk separasi /
    # anisotropi; kurva utama (res) tetap satu untuk alert. Lumpur (RM, RMF, RMC) dan kurva bukan ohm.m tidak ikut.
    rcols = [m for m in names if "OHM" in units.get(m, "") and not re.match(r"^RM(F|C)?(_|$)", m) and m != dname][:16]
    for m in rcols:
        df["r:" + m] = _to_num(raw[names[m]]).reindex(df.index)
    if units.get(cal or "", "") in ("MM",):
        df["cal"] = df["cal"] / 25.4
    elif units.get(cal or "", "") in ("CM",):
        df["cal"] = df["cal"] / 2.54
    df["res"] = df["res"].where(df["res"] > 0).clip(0.1, 10000)      # skala log; 60.000 HLLS = jenuh di casing
    for m in rcols:
        df["r:" + m] = df["r:" + m].where(df["r:" + m] > 0).clip(0.1, 10000)
    df = df[(df["md"] > 0)].sort_values("md")
    df["md"] = (df["md"] * 2).round() / 2
    df = df.groupby("md", as_index=False).mean()
    if df.empty:
        raise ValueError("File log tidak berisi data")
    return {"md": [round(x, 1) for x in df["md"]], "gr": [_f(x, 1) for x in df["gr"]], "cal": [_f(x, 2) for x in df["cal"]],
            "res": [_f(x, 2) for x in df["res"]], "gr_curve": gr, "cal_curve": cal, "res_curve": res, "md_min": float(df["md"].min()), "md_max": float(df["md"].max()),
            "res_all": {m: [_f(x, 2) for x in df["r:" + m]] for m in rcols if df["r:" + m].notna().sum() >= 10}}


# ---------------------------------------------------------------- interval helpers (port dari tool klien)
def intervals(d: np.ndarray, mask: np.ndarray, min_len: float, gap: float) -> list[list[float]]:
    out, s, prev = [], None, None
    for x, m in zip(d, mask):
        if not m:
            continue
        if s is None:
            s = x
        elif x - prev > gap:
            out.append([s, prev]); s = x
        prev = x
    if s is not None:
        out.append([s, prev])
    mg: list[list[float]] = []
    for a, b in out:
        if mg and a - mg[-1][1] <= gap:
            mg[-1][1] = b
        else:
            mg.append([a, b])
    return [z for z in mg if z[1] - z[0] >= min_len]


def cluster(ints: list[list[float]], gap: float) -> list[dict]:
    mg: list[dict] = []
    for a, b in sorted(ints):
        if mg and a - mg[-1]["b"] <= gap:
            mg[-1]["b"] = max(mg[-1]["b"], b); mg[-1]["parts"].append([a, b])
        else:
            mg.append({"a": a, "b": b, "parts": [[a, b]]})
    return mg


def _zones_from(d, mask, o) -> list[dict]:
    return [z for z in cluster(intervals(d, mask, 4, 6), o["cluster_gap"]) if z["b"] - z["a"] >= o["min_zone"]]


# ---------------------------------------------------------------- analisa
def _al(typ: str, level: str, a: float, b: float, evidence: str, rec: str, title: str | None = None, mag: float = 1.0) -> dict:
    """mag 0–3 = besarnya (mis. jumlah indikasi, kelebihan SFG, DLS) untuk skor prioritas."""
    score = LEVEL_W[level] * 10 + TYPE_W.get(typ, 1) + float(np.clip(mag, 0, 3))
    return {"type": typ, "level": level, "a": round(a), "b": round(b), "title": title or TYPES[typ][0],
            "color": TYPES[typ][1], "desc": evidence, "rec": rec, "score": round(score, 1)}


def prioritize(alerts: list[dict], top: int) -> list[dict]:
    """Tandai `show` untuk `top` alert prioritas (klien 16 Des: 16 WARNING + 8 ADVISORY terlalu banyak): yang terberat dari
    tiap jenis dulu, sisanya menurut skor.
    Urutan tetap per kedalaman; alert lain tetap ada di tabel dan bisa ditampilkan lagi."""
    ranked = sorted(alerts, key=lambda a: (-a["score"], a["a"]))
    first = {}
    for a in ranked:                         # tiap jenis risiko terwakili dulu (collapse, loss, sticking, DLS, wiper, …)
        first.setdefault(a["type"], a)
    order = list(first.values()) + [a for a in ranked if a is not first[a["type"]]]
    keep = {id(a) for a in order[:max(int(top), 0)]}
    return [{**a, "show": id(a) in keep} for a in alerts]


def packoff_filter(x: dict, o: dict) -> str | None:
    """Alasan indikasi pack-off TIDAK dipakai di peta, atau None. KOTABATAK 8,5" (78 pack-off): 44 terjadi saat flow
    12–45 % flow normal (pompa dinaikkan bertahap; normalisasi SPP ∝ Q^1,8 meleset di flow rendah), 30 saat bor dengan
    SPP naik 11–25 % (tekanan motor / bit saat on-bottom dibanding baseline yang ikut off-bottom)."""
    if x.get("detector") != "packoff":
        return None
    fl = next((f for f in x.get("facts") or [] if f.get("k") == "flow_in"), None) or {}
    v, e = fl.get("v"), fl.get("exp")
    if v is not None and e and v < o["po_min_flow_frac"] * e:
        return "low_flow"
    if o["po_onbottom_pct"] > 0 and x.get("state") in ("DRILL_ROT", "SLIDE") and (x.get("value") or 0) < o["po_onbottom_pct"]:
        return "on_bottom"
    return None


def repeated_here(x: dict, others: list[dict], ft_: float = 30.0, gap_min: float = 30.0) -> bool:
    """Pack-off lain di kedalaman yang sama (±ft_) tetapi pada waktu berbeda (≥ gap_min menit): wash / ream berulang di satu
    titik = masalah lubang, walau pompa belum penuh (KOTABATAK 4.435 ft, 12–13 Des: 5× dalam 15 jam). Satu sambungan
    (beberapa menit) tidak dihitung berulang."""
    t = pd.Timestamp(x["start"])
    return any(y is not x and y.get("detector") == "packoff" and abs(y["md"] - x["md"]) <= ft_
               and abs((pd.Timestamp(y["start"]) - t).total_seconds()) >= gap_min * 60 for y in others)


SURFACE_FT = 300.0            # bit di atas ini = rangkaian di permukaan (ganti BHA / persiapan casing)
CASING_STEP = (34.0, 48.0)    # jarak sambungan casing single R3 ±40 ft; DP stand PHR ±61 ft, single ±31 ft
RUN_KINDS = ("wiper", "casing", "skip")


def conn_step(bit: pd.Series) -> float | None:
    """Median jarak bit antar sambungan (berhenti ≥ 20 dtk) saat trip: casing per joint ±40 ft, DP per stand ±61 ft.
    KOTABATAK 15–16 Des: RIH dari permukaan 61 ft (stand DP), bukan casing."""
    b = bit.dropna()
    if len(b) < 20:
        return None
    b = b.resample("5s").median().dropna()
    still = b.diff().abs().rolling(4).max() < 0.3
    grp = (still != still.shift()).cumsum()
    stops = b[still].groupby(grp[still]).median()
    d = stops.diff().abs()
    d = d[(d > 15) & (d < 130)]
    return round(float(d.median()), 1) if len(d) >= 5 else None


def split_runs(bit: pd.Series, shoe: float) -> list[dict]:
    """Waktu setelah TD dibagi per run: run pertama = rangkaian bor di TD (wiper trip / POOH); berikutnya = setiap kali
    rangkaian turun lagi dari permukaan (BHA cleanout / HO / tricone, atau RIH casing). Jenis ditebak dari jarak sambungan."""
    b = bit.dropna()
    if b.empty:
        return []
    at_surf = b < SURFACE_FT
    grp = (at_surf != at_surf.shift()).cumsum()
    runs = []
    for _, seg in b.groupby(grp):
        if seg.iloc[0] < SURFACE_FT:
            continue
        step = conn_step(seg)
        first = not runs and seg.index[0] == b.index[0]
        casing = not first and step is not None and CASING_STEP[0] <= step <= CASING_STEP[1]
        runs.append({"start": iso(seg.index[0]), "end": iso(seg.index[-1]), "bit_min": round(float(seg.min())), "bit_max": round(float(seg.max())),
                     "step_ft": step, "open_hole": bool(seg.max() > shoe + 20), "to_surface": bool(seg.index[-1] < b.index[-1]),
                     "auto": "casing" if casing else "wiper",
                     "label": "Wiper trip / POOH (BHA bor)" if first else ("RIH casing" if casing else "Trip dari permukaan (BHA / DP)")})
    return runs


def phase(runs: list[dict] | None) -> str:
    """Klien 19 Des: "Preliminary prior to POOH" selama rangkaian bor belum sampai permukaan setelah TD;
    "Post POOH" setelah sampai permukaan (atau sudah ada run casing)."""
    return "post" if any(r.get("to_surface") or r.get("kind") == "casing" for r in runs or []) else "pre"


def _run_status(ev: list[dict], runs: list[dict] | None, a: float, b: float, tx) -> tuple[str, str]:
    """Tight spot per run trip BHA (klien 19 Des: BHA bor → BHA HO/TCB → casing): bersih di run berikutnya / berulang.
    Run dihitung hanya bila bit melewati interval itu. Kembali (status, teks)."""
    rr = [(i + 1, r) for i, r in enumerate(runs or []) if r.get("kind") == "wiper" and r.get("bit_min", 0) <= a and r.get("bit_max", 0) >= b]
    if not rr:
        return "", ""
    cnt = {i: sum(1 for x in ev if x.get("run") == i) for i, _ in rr}
    hit = [i for i, _ in rr if cnt[i]]
    lab = {"Wiper trip / POOH (BHA bor)": ("POOH BHA bor", "POOH drilling BHA"), "Trip dari permukaan (BHA / DP)": ("trip BHA", "BHA trip")}
    parts = "; ".join(f"run {i} ({tx(*lab.get(r.get('label'), (r.get('label'), r.get('label'))))}) {cnt[i]}×" for i, r in rr)
    last = rr[-1][0]
    if len(rr) == 1 or not hit:
        st = ""
    elif len(hit) >= 2 and last in hit:
        st = "repeat"
    elif last not in hit:
        st = "cleared"
    else:
        st = "new"
    note = {"repeat": tx(" → berulang: prioritas saat RIH casing.", " → repeated: priority when running casing."),
            "cleared": tx(f" → bersih di run {last}.", f" → clean on run {last}."),
            "new": tx(f" → baru muncul di run {last}.", f" → new on run {last}."), "": "."}[st]
    return st, tx(" Per run: ", " Per run: ") + parts + note


def plan_tracks(plan: pd.DataFrame, shoe: float, td: float, o: dict) -> tuple[dict, dict]:
    """Wellplan: DLS, inklinasi, tortuosity kumulatif plan di rentang shoe → TD, dan ringkasan open hole."""
    if plan is None or len(plan) < 2:
        return {}, {}
    tq = tortuosity(plan)
    t2 = tq[(tq["md"] > shoe - 100) & (tq["md"] <= td + 100)]
    sm = smooth_dls(tq["md"].to_numpy(float), tq["dl"].to_numpy(float), o["dls_smooth_ft"])[tq.index.get_indexer(t2.index)] if len(t2) else []
    # tortuosity open hole plan = integral dogleg shoe → TD (interpolasi kumulatif, titik plan tidak jatuh tepat di shoe/TD)
    at = lambda m: float(np.interp(m, tq["md"], tq["tort"]))
    oh = at(td) - at(shoe)
    seg = plan[(plan["md"] > shoe) & (plan["md"] <= td)]
    st = {"plan_tort_oh": _f(oh, 1), "plan_ti_oh": _f(oh / (td - shoe) * 100, 2) if td > shoe else None,
          "plan_dls_max": _f(seg["dls"].max(), 1) if len(seg) else None, "plan_tort_total": _f(at(td), 1),
          "plan_inc_td": _f(float(np.interp(td, plan["md"], plan["inc"])), 1)}
    return {"md": t2["md"].round(1).tolist(), "dls": [_f(x, 2) for x in t2["dls"]], "inc": [_f(x, 1) for x in t2["inc"]],
            "dls_smooth": [_f(x, 2) for x in sm], "tort": [_f(x, 1) for x in t2["tort"]]}, st


def tortuosity(sv: pd.DataFrame) -> pd.DataFrame:
    """Dogleg per course (°) = DLS × ΔMD / 100; tortuosity kumulatif dari permukaan (°)."""
    s = sv.dropna(subset=["md", "dls"]).sort_values("md").drop_duplicates("md")
    dl = (s["dls"].clip(lower=0) * s["md"].diff().fillna(s["md"].iloc[0] if len(s) else 0) / 100).fillna(0)
    return s.assign(dl=dl, tort=dl.cumsum())


def smooth_dls(md: np.ndarray, dl: np.ndarray, window: float) -> np.ndarray:
    """DLS rata-rata berbobot panjang course dalam jendela ±window/2 (°/100 ft)."""
    out = np.full(len(md), np.nan)
    for i, m in enumerate(md):
        k = (md > m - window / 2) & (md <= m + window / 2)
        j = np.flatnonzero(k)
        span = md[j[-1]] - (md[j[0] - 1] if j[0] > 0 else md[j[0]])
        out[i] = dl[j].sum() / span * 100 if span > 0 else np.nan
    return out


def analyze(*, shoe: float, td: float, bit: float, mw: float | None, survey: pd.DataFrame, ppfg: pd.DataFrame,
            drill: pd.DataFrame, log: dict | None, detections: list[dict], wiper: list[dict], opt: dict | None = None,
            vs_az: float | None = None, plan: pd.DataFrame | None = None, markers: list[dict] | None = None, lang: str = "id",
            casing_events: list[dict] | None = None, surge_in: dict | None = None, pooh_in: dict | None = None,
            runs: list[dict] | None = None, held_in: list[pd.DataFrame] | None = None, rih_in: dict | None = None) -> dict:
    o = {**DEFAULTS, **{k: v for k, v in (opt or {}).items() if v is not None}}
    en = lang == "en"
    tx = (lambda i, e: e) if en else (lambda i, e: i)
    R = REC_EN if en else REC
    traj, vs_az = trajectory(survey, vs_az)
    tvd_at = (lambda m: np.interp(m, traj["md"], traj["tvd"])) if len(traj) > 1 else (lambda m: np.asarray(m, float))
    d = np.arange(math.ceil(shoe + 2), math.floor(td) + 1, 2.0)
    tracks: dict = {"md": d.tolist()}
    alerts: list[dict] = []
    stats: dict = {}
    fg = np.full(len(d), np.nan)

    # --- PPFG vs MW (wellbore stability)
    if not ppfg.empty and len(d):
        pp_md = ppfg.dropna(subset=["md"]).sort_values("md")

        def col(c: str) -> np.ndarray:
            s = pp_md.dropna(subset=[c]) if c in pp_md else pp_md.iloc[0:0]
            if s.empty:
                return np.full(len(d), np.nan)
            inside = (d >= s["md"].min() - 1) & (d <= s["md"].max() + 1)
            return np.where(inside, np.interp(d, s["md"], s[c].astype(float)), np.nan)
        pp, fg, sfg = col("pp"), col("fg_min"), col("sfg")
        tracks.update({"pp": [_f(x, 2) for x in pp], "fg": [_f(x, 2) for x in fg], "sfg": [_f(x, 2) for x in sfg]})
        if mw:
            tv = tvd_at(d)
            dp = np.where(np.isfinite(pp), 0.052 * (mw - pp) * tv, np.nan)
            tracks["dp"] = [_f(x, 0) for x in dp]
            for z in _zones_from(d, dp > o["dp_limit"], o):
                ii = (d >= z["a"]) & (d <= z["b"])
                mx = np.nanmax(dp[ii])
                alerts.append(_al("diff", "WARNING" if mx > 1.5 * o["dp_limit"] else "ADVISORY", z["a"], z["b"],
                                  tx(f"PP turun ke {np.nanmin(pp[ii]):.1f} ppg; ΔP sampai {round(mx, -1):,.0f} psi (MW {mw:.1f}).",
                                     f"PP down to {np.nanmin(pp[ii]):.1f} ppg; ΔP up to {round(mx, -1):,.0f} psi (MW {mw:.1f})."),
                                  R["diff"].format(top=f"{max(shoe, z['a'] - 100):,.0f}"), mag=(mx / o["dp_limit"] - 1) * 4))
            for z in _zones_from(d, np.isfinite(sfg) & (sfg > mw - o["collapse_margin"]), o):
                ii = (d >= z["a"]) & (d <= z["b"])
                ex = np.nanmax(sfg[ii]) - mw
                alerts.append(_al("collapse", "WARNING" if ex >= 0.5 else "ADVISORY", z["a"], z["b"],
                                  tx(f"SFG sampai {np.nanmax(sfg[ii]):.1f} ppg > MW {mw:.1f} ppg (+{ex:.1f}).", f"SFG up to {np.nanmax(sfg[ii]):.1f} ppg > MW {mw:.1f} ppg (+{ex:.1f})."), R["collapse"], mag=ex * 2))
            for z in _zones_from(d, np.isfinite(fg) & (fg - mw < o["loss_margin"]), o):
                ii = (d >= z["a"]) & (d <= z["b"])
                lo = np.nanmin(fg[ii])
                alerts.append(_al("loss", "WARNING" if lo - mw < 0.5 else "ADVISORY", z["a"], z["b"],
                                  tx(f"FG min {lo:.1f} ppg, hanya {lo - mw:.1f} ppg di atas MW {mw:.1f}.", f"FG min {lo:.1f} ppg, only {lo - mw:.1f} ppg above MW {mw:.1f}."), R["loss"], mag=(o["loss_margin"] - (lo - mw)) * 2))
            stats.update({"pp_min": _f(np.nanmin(pp), 1) if np.isfinite(pp).any() else None,
                          "dp_max": _f(np.nanmax(dp), 0) if np.isfinite(dp).any() else None,
                          "fg_min": _f(np.nanmin(fg), 1) if np.isfinite(fg).any() else None,
                          "sfg_max": _f(np.nanmax(sfg), 1) if np.isfinite(sfg).any() else None})

    # --- surge / swab (klien 19 Des): kecepatan maksimum RIH casing (FG) dan POOH string bor (PP)
    if mw and surge_in and len(d) and not ppfg.empty:
        _surge_swab(d, tvd_at(d), pp, fg, mw, shoe, td, bit, surge_in, o, tracks, alerts, stats, tx, R)

    # --- data saat bor per kedalaman (ROP halus dari Navita, ECD terukur)
    if drill is not None and len(drill):
        dr = drill[(drill["md"] > shoe) & (drill["md"] <= td + 5)].copy()
        if mw and "ecd" in dr:      # ECD terukur tidak wajar (glitch sensor) dibuang
            dr.loc[(dr["ecd"] < mw - 0.5) | (dr["ecd"] > mw + 4), "ecd"] = np.nan
        tracks["drill"] = {"md": dr["md"].round(1).tolist(), "rop": [_f(x, 0) for x in dr["rop"]], "ecd": [_f(x, 2) for x in dr["ecd"]]}
        if dr["ecd"].notna().any() and np.isfinite(fg).any():
            fg_at = np.interp(dr["md"], d, np.where(np.isfinite(fg), fg, np.nan)) if len(d) else np.full(len(dr), np.nan)
            mg = fg_at - dr["ecd"].to_numpy(float)
            md_arr = dr["md"].to_numpy(float)
            for z in cluster(intervals(md_arr, np.isfinite(mg) & (mg < o["ecd_fg_margin"]), 1, 15), 50):
                ii = (md_arr >= z["a"]) & (md_arr <= z["b"])
                m = np.nanmin(mg[ii])
                alerts.append(_al("ecd_fg", "WARNING" if m < 0.2 else "ADVISORY", z["a"] - 2.5, z["b"] + 2.5,
                                  tx(f"ECD terukur saat bor sampai {np.nanmax(dr['ecd'].to_numpy(float)[ii]):.2f} ppg; margin ke FG min {m:.2f} ppg.",
                                     f"Measured ECD while drilling up to {np.nanmax(dr['ecd'].to_numpy(float)[ii]):.2f} ppg; min margin to FG {m:.2f} ppg."), R["ecd_fg"],
                                  mag=(o["ecd_fg_margin"] - m) * 6))
            stats["ecd_max"] = _f(dr["ecd"].max(), 2)
        stats["rop_med"] = _f(dr["rop"].median(), 0)

    # --- survey: dogleg & inklinasi
    sv = survey.dropna(subset=["md"]).sort_values("md") if len(survey) else survey
    if len(sv) and "dls" in sv:
        s2 = sv[(sv["md"] > shoe) & (sv["md"] <= td + 50)]
        tq = tortuosity(sv)
        t2 = tq[(tq["md"] > shoe) & (tq["md"] <= td + 50)]
        sm = smooth_dls(tq["md"].to_numpy(float), tq["dl"].to_numpy(float), o["dls_smooth_ft"])[tq.index.get_indexer(t2.index)] if len(t2) else []
        tracks["survey"] = {"md": s2["md"].round(1).tolist(), "dls": [_f(x, 2) for x in s2["dls"]], "inc": [_f(x, 1) for x in s2["inc"]],
                            "t_md": t2["md"].round(1).tolist(), "dls_smooth": [_f(x, 2) for x in sm], "tort": [_f(x, 1) for x in t2["tort"]]}
        if len(tq) > 1:
            oh = tq[(tq["md"] > shoe) & (tq["md"] <= td)]
            oh_len = float(oh["md"].max() - shoe) if len(oh) else 0.0
            stats["tort_total"] = _f(tq["tort"].iloc[-1], 1)
            stats["tort_oh"] = _f(oh["dl"].sum(), 1) if len(oh) else None
            stats["ti_oh"] = _f(oh["dl"].sum() / oh_len * 100, 2) if oh_len > 0 else None
        hi = s2[s2["dls"] >= o["dls_adv"]]
        for z in cluster([[m - 15, m + 15] for m in hi["md"]], 60):
            seg = s2[(s2["md"] >= z["a"]) & (s2["md"] <= z["b"])]
            k = seg["dls"].idxmax()
            alerts.append(_al("dls", "WARNING" if seg["dls"].max() >= o["dls_warn"] else "ADVISORY", max(z["a"], shoe), min(z["b"], td),
                              tx(f"DLS sampai {seg['dls'].max():.1f}°/100 ft di {seg.at[k, 'md']:,.0f} ft (inklinasi di titik itu {seg.at[k, 'inc']:.1f}°).",
                                 f"DLS up to {seg['dls'].max():.1f}°/100 ft at {seg.at[k, 'md']:,.0f} ft (inclination there {seg.at[k, 'inc']:.1f}°)."), R["dls"],
                              mag=seg["dls"].max() - o["dls_adv"]))
        stats["dls_max"] = _f(s2["dls"].max(), 1) if len(s2) else None
        stats["inc_max"] = _f(s2["inc"].max(), 1) if len(s2) else None

    # --- OH log: GR + caliper
    if log and len(d):
        lm = np.asarray(log["md"], float)
        g = np.asarray([np.nan if x is None else x for x in log["gr"]], float)
        c_raw = np.asarray([np.nan if x is None else x for x in log["cal"]], float)
        sel = (lm >= shoe + 5) & (lm <= td)
        lm, g, c_raw = lm[sel], g[sel], c_raw[sel]
        c = np.where(np.isfinite(c_raw) & (c_raw > o["invalid_cal"]), c_raw, np.nan)
        ug_cut, wo_cut = bit - o["ug_margin"], bit + o["wo_margin"]
        tracks["log"] = {"md": lm.tolist(), "gr": [_f(x, 1) for x in g], "cal": [_f(x, 2) for x in c_raw],
                         "res": [x for x, k in zip(log["res"], sel) if k] if log.get("res") else [], "res_curve": log.get("res_curve"),
                         "res_all": {m: [x for x, k in zip(v, sel) if k] for m, v in (log.get("res_all") or {}).items()},
                         "ug_cut": ug_cut, "wo_cut": wo_cut,
                         "invalid": intervals(lm, np.isfinite(c_raw) & (c_raw <= o["invalid_cal"]), 1, 10)}
        if np.isfinite(c).any():
            for z in cluster(intervals(lm, c > wo_cut, 5, 5), o["cluster_gap"]):
                if z["b"] - z["a"] < o["min_zone"]:
                    continue
                ii = (lm >= z["a"]) & (lm <= z["b"])
                med_gr = np.nanmedian(g[ii]) if np.isfinite(g[ii]).any() else np.nan
                alerts.append(_al("washout", "ADVISORY", z["a"], z["b"], f"Caliper {wo_cut:.1f}–{np.nanmax(c[ii]):.1f} in (bit {bit}).",
                                  R["washout"], "Washed-out shale" if med_gr > o["sand_gr"] else None, mag=np.nanmax(c[ii]) - wo_cut))
            for z in cluster(intervals(lm, c < ug_cut, 3, 5), o["cluster_gap"]):
                if z["b"] - z["a"] < o["min_zone"]:
                    continue
                ii = (lm >= z["a"]) & (lm <= z["b"]) & (c < ug_cut)
                sand = float(np.mean(g[ii] < o["sand_gr"])) if ii.any() else 0.0
                mn = np.nanpercentile(c[ii], 2) if ii.any() else ug_cut
                alerts.append(_al("undergauge", "WARNING" if sand >= 0.5 else "ADVISORY", z["a"], z["b"],
                                  f"Caliper {mn:.1f}–{ug_cut:.1f} in{tx(' di sand', ' in sand') + ' (GR < ' + str(int(o['sand_gr'])) + ')' if sand >= 0.5 else ''}.",
                                  R["undergauge"], "Undergauge sands" if sand >= 0.5 else None, mag=(ug_cut - mn) * 4))

    # --- kejadian saat bor (sistem ini)
    dd = [x for x in detections if x.get("md") is not None and shoe <= x["md"] <= td and x.get("detector") in HOLE_DETECTORS]
    flt = [packoff_filter(x, o) for x in dd]
    flt = [None if r == "low_flow" and repeated_here(x, dd) else r for x, r in zip(dd, flt)]
    tracks["events"] = [{"md": round(x["md"]), "label": x["label"], "level": x["level"], "time": x["start"],
                         "detector": x.get("detector"), "filtered": r} for x, r in zip(dd, flt)]
    stats["po_total"] = sum(x["detector"] == "packoff" for x in dd)
    stats["po_filtered"] = {k: sum(r == k for r in flt) for k in ("low_flow", "on_bottom")}
    da = [x for x, r in zip(dd, flt) if x["detector"] in HOLE_ALERT and not r]
    for z in cluster([[x["md"] - 10, x["md"] + 10] for x in da], 30):
        ev = [x for x in da if z["a"] <= x["md"] <= z["b"]]
        strong = [x for x in ev if x["level"] in ("WARNING", "CRITICAL")]
        if len(ev) < o["hole_min_n"] and not any(x["level"] == "CRITICAL" for x in ev):
            continue
        strong = strong if len(strong) >= 2 or any(x["level"] == "CRITICAL" for x in ev) else []
        kinds = pd.Series([x["detector"] for x in ev]).value_counts()
        top = kinds.index[0]
        key = "hole_packoff" if top == "packoff" else "hole_torque" if top == "torque" else "hole_tight"
        labels = pd.Series([x["label"] for x in ev]).value_counts()
        first = min(pd.Timestamp(x["start"]) for x in ev)
        alerts.append(_al("hole", "WARNING" if strong else "ADVISORY", z["a"], z["b"],
                          tx(f"{len(ev)} indikasi saat bor ({', '.join(f'{k} {v}×' for k, v in labels.head(3).items())}); pertama {first.tz_convert('Asia/Jakarta'):%d %b %H:%M} WIB.",
                             f"{len(ev)} indications while drilling ({', '.join(f'{EVENT_EN.get(k, k)} {v}×' for k, v in labels.head(3).items())}); first {first.tz_convert('Asia/Jakarta'):%d %b %H:%M} WIB."),
                          R[key], {"hole_packoff": "Pack-off / hole cleaning", "hole_torque": "Torque tinggi saat bor"}.get(key, "Tight spot saat bor"),
                          mag=len(ev) / 3 + len(strong) / 3))

    # --- overpull / set-down setelah TD (wiper trip)
    def amt(x):
        v, b_ = x.get("value"), x.get("baseline")
        return (v - b_) if v is not None and b_ is not None else 0.0
    wp = [x for x in wiper if x.get("md") is not None and shoe - 50 <= x["md"] <= td + 5 and amt(x) >= o["wiper_klb"]]
    for z in cluster([[x["md"] - 10, x["md"] + 10] for x in wp], 100):
        ev = [x for x in wp if z["a"] <= x["md"] <= z["b"]]
        mx = max(ev, key=amt)
        lst = ", ".join(f"{amt(x):.0f} @ {x['md']:,.0f}" for x in sorted(ev, key=lambda x: x["md"])[:6])
        st, rtxt = _run_status(ev, runs, z["a"], z["b"], tx)
        lvl = "WARNING" if amt(mx) >= o["wiper_warn_klb"] or st == "repeat" else "ADVISORY"
        if st == "cleared":
            lvl = "ADVISORY"
        al = _al("wiper", lvl, max(z["a"], shoe), min(z["b"], td),
                 tx(f"{len(ev)}× overpull / set-down setelah TD, terbesar {amt(mx):.0f} klb di {mx['md']:,.0f} ft (klb @ ft: {lst}{'…' if len(ev) > 6 else ''}).",
                    f"{len(ev)}× overpull / set-down after TD, largest {amt(mx):.0f} klb at {mx['md']:,.0f} ft (klb @ ft: {lst}{'…' if len(ev) > 6 else ''}).")
                 + rtxt + _litho(tracks.get("log"), z["a"], z["b"], o, tx), R["wiper"],
                 mag=amt(mx) / 10 * {"repeat": 1.5, "cleared": 0.5}.get(st, 1.0))
        al["run_status"] = st or None
        alerts.append(al)

    # --- POOH setelah TD (klien 19 Des): kecepatan per stand vs batas swab, hole fill dari trip tank
    if pooh_in:
        pooh_check(pooh_in, tracks, alerts, stats, shoe, td, o, tx, R)

    # --- set-down / overpull saat RIH casing (klien 17 Des): dipisah dari wiper trip, catatan untuk run berikutnya
    cp = [x for x in casing_events or [] if x.get("md") is not None and shoe - 50 <= x["md"] <= td + 5 and amt(x) >= o["wiper_klb"]]
    for z in cluster([[x["md"] - 10, x["md"] + 10] for x in cp], 100):
        ev = [x for x in cp if z["a"] <= x["md"] <= z["b"]]
        mx = max(ev, key=amt)
        lst = ", ".join(f"{amt(x):.0f} @ {x['md']:,.0f}" for x in sorted(ev, key=lambda x: x["md"])[:6])
        alerts.append(_al("casing_rih", "WARNING" if amt(mx) >= o["wiper_warn_klb"] else "ADVISORY", max(z["a"], shoe - 50), min(z["b"], td),
                          tx(f"{len(ev)}× set-down / overpull saat RIH casing, terbesar {amt(mx):.0f} klb di {mx['md']:,.0f} ft (klb @ ft: {lst}{'…' if len(ev) > 6 else ''}).",
                             f"{len(ev)}× set-down / overpull while running casing, largest {amt(mx):.0f} klb at {mx['md']:,.0f} ft (klb @ ft: {lst}{'…' if len(ev) > 6 else ''}).")
                          + _litho(tracks.get("log"), z["a"], z["b"], o, tx), R["casing_rih"], mag=amt(mx) / 10))

    # --- kecepatan aktual RIH casing per joint vs batas surge (klien 19 Des)
    if rih_in:
        rih_check(rih_in, tracks, alerts, stats, shoe, td, o, tx, R)

    # --- jendela pompa aman saat washdown casing (klien 19 Des: batas SPP 1200 psi → ppg, SFG … FG min)
    if mw and surge_in and len(d) and not ppfg.empty and np.isfinite(fg).any():
        cal = ecd_factor(drill, surge_in, shoe, td, bit, tvd_at) if drill is not None else None
        pump_check(d, tvd_at(d), pp, fg, sfg, mw, shoe, td, bit, surge_in, (rih_in or {}).get("pump") or [], o, tracks, alerts, stats, tx, R, cal)

    # --- casing tertahan / dikerja lama (klien 19 Des: KOTABATAK ±6,5 jam di 5.390–5.430 ft, tidak muncul sebagai alert)
    for df in held_in or []:
        held_check(df, alerts, shoe, td, o, tx, R, tracks.get("log"))

    alerts = [a for a in alerts if a["b"] > a["a"]]
    if en:
        for a in alerts:
            a["title"] = TITLE_EN.get(a["title"], a["title"])

    # --- wellplan: plan vs aktual (DLS, inklinasi, tortuosity) + titik / formasi dari kolom Comments
    pt, pst = plan_tracks(plan, shoe, td, o)
    if pt:
        tracks["plan"] = pt
        stats.update(pst)
    if markers:
        tracks["markers"] = [m for m in markers if shoe - 50 <= m["md"] <= td + 50 and m.get("kind") in ("formation", "casing")]
    # klien 20 Des (well schematic): zona PPFG open hole diwarnai (depleted ΔP > batas / collapse / low FG), dari semua zona
    # sebelum dipangkas MAX_ALERTS
    sch_zones = [{"kind": {"diff": "depleted", "collapse": "collapse", "loss": "low_fg"}[a["type"]], "a": a["a"], "b": a["b"], "level": a["level"]}
                 for a in alerts if a["type"] in ("diff", "collapse", "loss")]
    alerts.sort(key=lambda a: (a["a"], -LEVEL_W[a["level"]]))
    alerts = prioritize(alerts[:MAX_ALERTS], o["show_top"])

    # --- skema & callout
    sch = {"md": traj["md"].round(1).tolist(), "tvd": traj["tvd"].round(1).tolist(), "vs": traj["vs"].round(1).tolist(),
           "inc": traj["inc"].round(2).tolist(), "vs_az": round(vs_az, 1)}
    if len(traj) > 1:
        k = traj.index[traj["inc"] >= 1.5]
        kop = float(traj["md"].iloc[k[0] - 1]) if len(k) and k[0] > 0 else None
        mx = traj.loc[traj["inc"].idxmax()]
        at = lambda m: {"md": round(m), "tvd": round(float(tvd_at(m))), "vs": round(float(np.interp(m, traj["md"], traj["vs"]))),
                        "inc": round(float(np.interp(m, traj["md"], traj["inc"])), 1)}
        sch["callouts"] = {"kop": at(kop) if kop else None, "max_inc": {**at(float(mx["md"])), "inc": round(float(mx["inc"]), 1)},
                           "shoe": at(shoe), "td": at(td)}
        # klien 20 Des: keterangan baris kedua callout (contoh HTML klien)
        inc, mdv = traj["inc"].to_numpy(float), traj["md"].to_numpy(float)
        if kop:   # build sampai inklinasi tangen pertama: puncak lokal pertama setelah KOP (inc ≥ maks − 0,3° atau mulai turun)
            j0 = int(np.searchsorted(mdv, kop))
            j = j0
            while j + 1 < len(inc) and inc[j + 1] >= inc[j] - 0.05:
                j += 1
            sch["callouts"]["build_to"] = {"inc": round(float(inc[j]), 1), "md": round(float(mdv[j]))}
        i_shoe = float(np.interp(shoe, mdv, inc))
        if i_shoe < 1 and len(inc) > 1:     # vertikal (< 1°) sejak MD terakhir dengan inc ≥ 1° di atas shoe
            up = np.flatnonzero((mdv <= shoe) & (inc >= 1))
            if len(up):
                sch["callouts"]["shoe"]["vertical_from"] = round(float(mdv[up[-1] + 1])) if up[-1] + 1 < len(mdv) else None
        dep = [z for z in sch_zones if z["kind"] == "depleted"]
        if dep and tracks.get("pp"):
            z = dep[0]
            ppv = np.array([np.nan if v is None else v for v in tracks["pp"]], float)
            ii = (d >= z["a"]) & (d <= z["b"])
            sch["callouts"]["top_depleted"] = {**at(float(z["a"])), "pp_min": _f(np.nanmin(ppv[ii]), 1) if np.isfinite(ppv[ii]).any() else None}
    sch["zones"] = sch_zones
    sch["markers"] = [{"md": round(float(m["md"]), 1), "name": m.get("name", ""), "kind": m.get("kind"),
                       "tvd": round(float(tvd_at(m["md"]))), "vs": round(float(np.interp(m["md"], traj["md"], traj["vs"]))) if len(traj) > 1 else 0}
                      for m in (markers or []) if m.get("kind") in ("formation", "casing") and 0 < float(m["md"]) <= td + 50]
    stats["n_warning"] = sum(a["level"] == "WARNING" for a in alerts)
    stats["n_advisory"] = sum(a["level"] == "ADVISORY" for a in alerts)
    return {"opt": o, "shoe": shoe, "td": td, "bit": bit, "mw": mw, "tracks": tracks, "zones": alerts,
            "schematic": sch, "stats": stats, "suggest": suggestions(shoe, td, mw, alerts, wiper, o, en), "lang": "en" if en else "id"}


def held_episodes(bit: pd.Series, shoe: float, td: float, o: dict) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Rentang waktu bit casing ≥ held_h jam dalam rentang held_ft (median 1 menit), di open hole dan bukan di TD.
    Episode berurutan (jeda ≤ 30 menit, rentang gabungan ≤ 1,5 × held_ft) digabung. Washdown pelan (KOTABATAK ±47 ft/jam)
    tidak ikut karena dalam 2 jam bergerak > 40 ft."""
    b = bit.dropna().resample("1min").median().dropna()
    v, t = b.to_numpy(), b.index
    eps: list[list] = []
    i, n = 0, len(v)
    while i < n:
        if v[i] < shoe or v[i] > td - 30:
            i += 1
            continue
        lo = hi = v[i]
        j = i
        while j + 1 < n and max(hi, v[j + 1]) - min(lo, v[j + 1]) <= o["held_ft"] and (t[j + 1] - t[j]).total_seconds() <= 600:
            j += 1
            lo, hi = min(lo, v[j]), max(hi, v[j])
        if (t[j] - t[i]).total_seconds() >= o["held_h"] * 3600 * 0.5:     # setengah batas: digabung dulu, disaring setelahnya
            if eps and (t[i] - eps[-1][1]).total_seconds() <= 1800 and max(hi, eps[-1][3]) - min(lo, eps[-1][2]) <= 1.5 * o["held_ft"] and hi <= td - 30:
                eps[-1][1], eps[-1][2], eps[-1][3] = t[j], min(lo, eps[-1][2]), max(hi, eps[-1][3])
            elif hi <= td - 30:
                eps.append([t[i], t[j], lo, hi])
            i = j + 1
        else:
            i += 1
    return [(a, b_) for a, b_, *_ in eps if (b_ - a).total_seconds() >= o["held_h"] * 3600]


def held_check(df: pd.DataFrame, alerts: list, shoe: float, td: float, o: dict, tx, R: dict, log: dict | None) -> None:
    """Alert casing tertahan: durasi, interval, beban tarik maks vs pick-up normal 3 jam sebelumnya, slack-off min vs normal
    (tidak termasuk in-slips: hookload ≈ berat block), pompa."""
    if df is None or df.empty or "bit_depth" not in df or "hookload" not in df:
        return
    end = df.index[-1]
    h = df["hookload"]
    blk = float(h.quantile(0.05))                              # in-slips = berat block
    v = df["bit_depth"].diff() / df.index.to_series().diff().dt.total_seconds() * 60    # ft/menit, + = turun
    vs = v.rolling(5, min_periods=1).mean()
    free = h > blk + 15
    for a, b in held_episodes(df["bit_depth"], shoe, td, o):
        pre = slice(a - pd.Timedelta(hours=3), a)
        pu = h[pre][(vs[pre] < -3) & free[pre]].median()
        so = h[pre][(vs[pre] > 3) & free[pre]].median()
        seg = df.loc[a:b]
        hs = seg["hookload"]
        top = float(hs.quantile(0.998))
        lowv = hs[hs > blk + 15]
        low = float(lowv.quantile(0.01)) if len(lowv) > 20 else None
        dur = (b - a).total_seconds() / 3600
        md0, md1 = float(seg["bit_depth"].min()), float(seg["bit_depth"].max())
        op = top - pu if pu == pu else None
        sd = so - low if so == so and low is not None else None
        gpm = float(seg["flow_in"].median()) if "flow_in" in seg and seg["flow_in"].notna().any() else None
        still = (end - b).total_seconds() <= 600
        wib = lambda x: x.tz_convert("Asia/Jakarta").strftime("%d/%m %H:%M")   # noqa: E731
        parts_i = [f"Casing tertahan {dur:.1f} jam di {md0:,.0f}–{md1:,.0f} ft ({wib(a)}–{wib(b)} WIB{', masih berlangsung di data terakhir' if still else ''})."]
        parts_e = [f"Casing held {dur:.1f} h at {md0:,.0f}–{md1:,.0f} ft ({wib(a)}–{wib(b)} WIB{', still ongoing at last data' if still else ''})."]
        if op is not None:
            parts_i.append(f" Tarikan maks {top:.0f} klb vs pick-up normal {pu:.0f} klb (overpull ±{op:.0f} klb).")
            parts_e.append(f" Max pull {top:.0f} klb vs normal pick-up {pu:.0f} klb (overpull ±{op:.0f} klb).")
        if sd is not None and sd > 0:
            parts_i.append(f" Slack-off min {low:.0f} klb vs normal {so:.0f} klb (set-down ±{sd:.0f} klb; in-slips ±{blk:.0f} klb tidak dihitung).")
            parts_e.append(f" Min slack-off {low:.0f} klb vs normal {so:.0f} klb (set-down ±{sd:.0f} klb; in-slips ±{blk:.0f} klb excluded).")
        if gpm is not None:
            parts_i.append(f" Pompa median {gpm:.0f} gpm." if gpm >= 50 else " Pompa mati sebagian besar waktu.")
            parts_e.append(f" Pumps median {gpm:.0f} gpm." if gpm >= 50 else " Pumps off most of the time.")
        worst = max(op or 0, sd or 0)
        lvl = "WARNING" if worst >= o["wiper_warn_klb"] or dur >= 2 * o["held_h"] or still else "ADVISORY"
        alerts.append(_al("casing_held", lvl, md0 - 10, md1 + 10, tx("".join(parts_i), "".join(parts_e)) + _litho(log, md0, md1, o, tx),
                          R["casing_held"], mag=min(3.0, dur / o["held_h"] + worst / 50)))


def _litho(lg: dict | None, a: float, b: float, o: dict, tx) -> str:
    """Litologi interval dari GR log (klien 19 Des): shale (tight hole / swelling) vs sand (differential / undergauge)."""
    if not lg or not lg.get("md"):
        return ""
    md = np.asarray(lg["md"], float)
    g = np.asarray([np.nan if x is None else x for x in lg["gr"]], float)
    ii = (md >= a - 10) & (md <= b + 10) & np.isfinite(g)
    if ii.sum() < 3:
        return ""
    m = float(np.median(g[ii]))
    if m >= o["shale_gr"]:
        return tx(f" Litologi: shale (GR median {m:.0f} API).", f" Lithology: shale (median GR {m:.0f} API).")
    if m <= o["sand_gr"]:
        return tx(f" Litologi: sand (GR median {m:.0f} API).", f" Lithology: sand (median GR {m:.0f} API).")
    return tx(f" Litologi: campuran sand–shale (GR median {m:.0f} API).", f" Lithology: mixed sand–shale (median GR {m:.0f} API).")


def pooh_check(pi: dict, tracks: dict, alerts: list, stats: dict, shoe: float, td: float, o: dict, tx, R) -> None:
    """Stand POOH (TOH setelah TD, run wiper / POOH BHA): kecepatan gerak puncak (= rata-rata × peak_factor) dibanding batas
    swab model di kedalaman itu; hole fill per `fill_block` stand = turunnya trip tank (isi ulang trip tank diabaikan)
    dibanding perpindahan baja pipa yang dicabut (berat DP / 2.751 lb/bbl, +7 % tool joint)."""
    st = pd.DataFrame(pi.get("stands") or [])
    if st.empty:
        return
    st = st[st["dir"] == "TOH"].copy()
    if st.empty:
        return
    st["t"] = pd.to_datetime(st["t"], utc=True)
    st = st.sort_values("t").reset_index(drop=True)
    pf = float(((tracks.get("surge") or {}).get("peak_factor")) or 1.5)
    st["fpm"] = st["ft"] / st["out_min"].where(st["out_min"] > 0)
    st["peak"] = st["fpm"] * pf
    sw = tracks.get("surge") or {}
    lim = np.full(len(st), np.nan)
    if sw.get("pooh") and sw.get("md"):
        smd = np.asarray(sw["md"], float)
        sv = np.asarray([sw.get("cap", 300.0) if v is None else v for v in sw["pooh"]], float)
        lim = np.interp(st["md"] + st["ft"] / 2, smd, sv, left=np.nan, right=sv[-1])
    st["lim"] = lim
    st["over"] = np.isfinite(st["lim"]) & (st["peak"] > st["lim"])
    out = {"stands": [{"t": r.t.isoformat(), "md": round(r.md), "ft": r.ft, "fpm": _f(r.fpm, 0), "peak": _f(r.peak, 0),
                       "lim": _f(r.lim, 0), "over": bool(r.over), "trip": int(r.trip)} for r in st.itertuples()],
           "peak_factor": pf, "pipe": pi.get("pipe"), "disp_bbl_ft": None, "fill": [], "tt": bool(pi.get("tt") is not None)}
    ov = st[st["over"] & (st["md"] >= shoe - 50)]
    for z in cluster([[r.md, r.md + r.ft] for r in ov.itertuples()], 150):
        e = ov[(ov["md"] >= z["a"] - 1) & (ov["md"] <= z["b"] + 1)]
        k = (e["peak"] - e["lim"]).idxmax()
        alerts.append(_al("pooh_fast", "ADVISORY", max(z["a"], shoe), min(z["b"], td),
                          tx(f"{len(e)} stand POOH melewati batas swab: puncak ±{e.at[k, 'peak']:.0f} ft/menit (rata-rata {e.at[k, 'fpm']:.0f}) di {e.at[k, 'md']:,.0f} ft, batas {e.at[k, 'lim']:.0f} ft/menit.",
                             f"{len(e)} POOH stands above the swab limit: peak ±{e.at[k, 'peak']:.0f} ft/min (average {e.at[k, 'fpm']:.0f}) at {e.at[k, 'md']:,.0f} ft, limit {e.at[k, 'lim']:.0f} ft/min."),
                          R["pooh_fast"], mag=len(e) / 3))
    # hole fill
    tt = pi.get("tt")
    od = pi.get("pipe_od")
    ppf = o.get("pipe_ppf") or (DP_PPF[min(DP_PPF, key=lambda k: abs(k - od))] if od else 0.0)
    disp = ppf * 1.07 / 2751 if ppf else None
    out["disp_bbl_ft"] = _f(disp, 4) if disp else None
    if tt is not None and disp and len(tt) > 10:
        tts = tt.dropna().sort_index()
        tts = tts.resample("30s").median().interpolate(limit=4)
        dv = tts.diff()
        refill = dv > 1.0                               # isi ulang trip tank (pompa transfer) bukan hole fill
        for trip, g in st.groupby("trip"):
            g = g.reset_index(drop=True)
            nb = max(int(o["fill_block"]), 1)
            for i in range(0, len(g) - nb + 1, nb):
                b = g.iloc[i:i + nb]
                if "pumping" in b and b["pumping"].any():   # pump out: trip tank ikut sirkulasi, tidak dinilai
                    continue
                a_t, b_t = b["t"].iloc[0] - pd.Timedelta(minutes=1), b["t"].iloc[-1] + pd.Timedelta(minutes=float(b["out_min"].iloc[-1]) + 2)
                seg = dv[(dv.index >= a_t) & (dv.index <= b_t)]
                if seg.notna().sum() < 4:
                    continue
                act = float(-seg[~refill.reindex(seg.index, fill_value=False)].clip(upper=0).sum())
                ft_ = float(b["ft"].sum())
                exp = disp * ft_
                if exp < o["fill_min_bbl"]:
                    continue
                md_a, md_b = float(b["md"].min()), float(b["md"].max() + b["ft"].iloc[0])
                out["fill"].append({"md_a": round(md_a), "md_b": round(md_b), "t": b["t"].iloc[0].isoformat(), "actual_bbl": round(act, 2),
                                    "expected_bbl": round(exp, 2), "ratio": round(act / exp, 2), "short": False, "trip": int(trip), "n": len(b)})
        # kurang dari perpindahan baja = pasti kurang (WARNING); kurang dari sebagian median trip itu (pipa basah) = ADVISORY
        for trip, fs in pd.DataFrame(out["fill"]).groupby("trip") if out["fill"] else []:
            med = float(fs["ratio"].median())
            for j in fs.index:
                f = out["fill"][j]
                abs_short = f["ratio"] < o["fill_short_ratio"]
                rel_short = len(fs) >= 3 and f["ratio"] < o["fill_rel_ratio"] * med
                if not (abs_short or rel_short):
                    continue
                f["short"] = True
                if f["md_b"] < shoe - 50:
                    continue
                t0 = pd.Timestamp(f["t"]).tz_convert("Asia/Jakarta")
                ref = tx(f"perpindahan baja {f['expected_bbl']:.2f} bbl (rasio {f['ratio']:.2f})", f"steel displacement {f['expected_bbl']:.2f} bbl (ratio {f['ratio']:.2f})") if abs_short else \
                    tx(f"median trip ini {med:.2f}× perpindahan baja, blok ini {f['ratio']:.2f}×", f"this trip's median {med:.2f}× steel displacement, this block {f['ratio']:.2f}×")
                alerts.append(_al("swab_fill", "WARNING" if abs_short else "ADVISORY", max(f["md_a"], shoe), min(f["md_b"], td),
                                  tx(f"Hole fill {f['actual_bbl']:.2f} bbl untuk {f['md_b'] - f['md_a']:,.0f} ft POOH ({f['n']} stand, {t0:%d/%m %H:%M} WIB); {ref}.",
                                     f"Hole fill {f['actual_bbl']:.2f} bbl for {f['md_b'] - f['md_a']:,.0f} ft POOH ({f['n']} stands, {t0:%d/%m %H:%M} WIB); {ref}."),
                                  R["swab_fill"], mag=(1 - min(f["ratio"] / max(med, 1e-6), 1)) * 3))
    tracks["pooh"] = out
    stats["pooh"] = {"n": int(len(st)), "over": int(st["over"].sum()), "fill_n": len(out["fill"]),
                     "fill_short": sum(f["short"] for f in out["fill"]),
                     "fill_ratio_med": _f(float(np.median([f["ratio"] for f in out["fill"]])), 2) if out["fill"] else None, "tt": out["tt"]}


def rih_check(ri: dict, tracks: dict, alerts: list, stats: dict, shoe: float, td: float, o: dict, tx, R) -> None:
    """Joint TIH di run casing: kecepatan puncak (= rata-rata gerak × peak_factor) dibanding batas surge RIH casing di
    kedalaman shoe casing itu. Joint dengan pompa (washdown) digambar tetapi tidak dinilai: model surge tanpa sirkulasi."""
    st = pd.DataFrame(ri.get("joints") or [])
    if st.empty or "dir" not in st:
        return
    st = st[st["dir"] == "TIH"].copy()
    if st.empty:
        return
    st["t"] = pd.to_datetime(st["t"], utc=True)
    st = st.sort_values("t").reset_index(drop=True)
    sw = tracks.get("surge") or {}
    pf = float(sw.get("peak_factor") or 1.5)
    st["fpm"] = st["ft"] / st["out_min"].where(st["out_min"] > 0)
    st["peak"] = st["fpm"] * pf
    st["mid"] = st["md"] + st["ft"] / 2
    lim = np.full(len(st), np.nan)
    if sw.get("rih") and sw.get("md"):
        smd = np.asarray(sw["md"], float)
        sv = np.asarray([sw.get("cap", 300.0) if v is None else v for v in sw["rih"]], float)
        lim = np.interp(st["mid"], smd, sv, left=np.nan, right=sv[-1])
    st["lim"] = lim
    pump = st["pumping"].fillna(False).astype(bool) if "pumping" in st else pd.Series(False, index=st.index)
    st["pump"] = pump
    st["over"] = np.isfinite(st["lim"]) & (st["peak"] > st["lim"]) & ~pump
    tracks["rih"] = {"joints": [{"t": r.t.isoformat(), "md": round(r.md), "ft": r.ft, "fpm": _f(r.fpm, 0), "peak": _f(r.peak, 0),
                                 "lim": _f(r.lim, 0), "over": bool(r.over), "pump": bool(r.pump)} for r in st.itertuples()],
                     "peak_factor": pf}
    oh = st[st["mid"] >= shoe - 50]
    stats["rih"] = {"n": int(len(st)), "oh": int(len(oh)), "over": int(st["over"].sum()), "pump": int(pump.sum()),
                    "peak_med_oh": _f(float(oh["peak"].median()), 0) if len(oh) and oh["peak"].notna().any() else None}
    ov = st[st["over"] & (st["mid"] >= shoe - 50)]
    for z in cluster([[r.md, r.md + r.ft] for r in ov.itertuples()], 150):
        e = ov[(ov["md"] >= z["a"] - 1) & (ov["md"] <= z["b"] + 1)]
        k = (e["peak"] / e["lim"]).idxmax()
        ratio = float(e.at[k, "peak"] / e.at[k, "lim"])
        alerts.append(_al("rih_fast", "WARNING" if ratio >= 1.2 or len(e) >= 3 else "ADVISORY", max(z["a"], shoe), min(z["b"], td),
                          tx(f"{len(e)} joint casing melewati batas surge: puncak ±{e.at[k, 'peak']:.0f} ft/menit (rata-rata {e.at[k, 'fpm']:.0f}) di {e.at[k, 'md']:,.0f} ft, batas {e.at[k, 'lim']:.0f} ft/menit ({e.at[k, 't'].tz_convert('Asia/Jakarta'):%d/%m %H:%M} WIB).",
                             f"{len(e)} casing joints above the surge limit: peak ±{e.at[k, 'peak']:.0f} ft/min (average {e.at[k, 'fpm']:.0f}) at {e.at[k, 'md']:,.0f} ft, limit {e.at[k, 'lim']:.0f} ft/min ({e.at[k, 't'].tz_convert('Asia/Jakarta'):%d/%m %H:%M} WIB)."),
                          R["rih_fast"], mag=len(e) / 3 + (ratio - 1) * 3))


def _surge_swab(d, tv, pp, fg, mw, shoe, td, bit, si: dict, o: dict, tracks: dict, alerts: list, stats: dict, tx, R) -> None:
    from . import surge as sg   # noqa: PLC0415
    so = {**sg.DEFAULTS, **{k: o[k] for k in sg.DEFAULTS if k in o}}
    r, cid = si["rheo"], si["casing_id"]
    out = {"cap": so["v_cap"], "peak_factor": so["peak_factor"], "casing": si.get("casing_label"), "string": si.get("string_name"),
           "pv": r.pv, "yp": r.yp, "rheo_src": si.get("rheo_src"), "kc": so["kc"],
           "surge_margin": so["surge_margin"], "swab_margin": so["swab_margin"]}
    runs = []
    if si.get("casing_od") and si["casing_od"] < bit - 0.1:
        od = float(si["casing_od"])
        nom = min(sg.CASING_ID_NOM, key=lambda k: abs(k - od))
        c_id = si.get("casing_inner") or (sg.CASING_ID_NOM[nom] if abs(nom - od) < 0.2 else od - 0.7)
        out["closed"] = bool(so["casing_closed"])
        runs.append(("surge", "rih", ((si.get("casing_label") or "casing", od, None, None, o["joint_ft"]),),
                     fg - so["surge_margin"], o["joint_ft"], 0.0 if so["casing_closed"] else c_id))
    if si.get("string"):
        runs.append(("swab", "pooh", si["string"], pp + so["swab_margin"], o["stand_ft"], 0.0))
    for typ, key, string, bound, L, di in runs:
        res = sg.limits(shoe=shoe, td=td, mw=mw, r=r, hole=bit, casing_id=cid, string=string, z=d, tvd=tv, bound=bound,
                        mode="surge" if typ == "surge" else "swab", o=so, di=di)
        out["md"], out[key], out[key + "_at"] = res["md"], res["v"], res["limit_md"]
        md_a = np.asarray(res["md"], float)
        v = np.asarray([np.nan if x is None else x for x in res["v"]], float)
        if not np.isfinite(v).any():
            continue
        k = int(np.nanargmin(v))
        stats[key + "_min"] = {"v": _f(v[k], 0), "md": round(md_a[k]), "at": res["limit_md"][k]}
        step = so["step_ft"]
        for z in cluster(intervals(md_a, np.isfinite(v) & (v > 0) & (v < o[typ + "_adv_fpm"]), 0, step * 1.5), step * 2):
            ii = (md_a >= z["a"] - 1e-6) & (md_a <= z["b"] + 1e-6)
            j = np.where(ii)[0][int(np.nanargmin(v[ii]))]
            vm, at = float(v[j]), res["limit_md"][j]
            secs = sg.secs_per(L, vm, so["peak_factor"])
            sec_t = f"{secs:.0f}" if secs else "—"
            lim = float(np.interp(at, d, bound)) if at is not None else float("nan")
            if typ == "surge":
                ev = tx(f"Model surge (casing {si.get('casing_label') or ''} {'closed-end' if so['casing_closed'] else 'auto-fill'}, PV {r.pv:g}/YP {r.yp:g}): kecepatan RIH maks {vm:.0f} ft/menit "
                        f"saat shoe casing di {md_a[j]:,.0f} ft; batas di {at:,.0f} ft (FG − {so['surge_margin']:g} = {lim:.2f} ppg, MW {mw:.2f}).",
                        f"Surge model (casing {si.get('casing_label') or ''} {'closed-end' if so['casing_closed'] else 'auto-fill'}, PV {r.pv:g}/YP {r.yp:g}): max running speed {vm:.0f} ft/min "
                        f"with the casing shoe at {md_a[j]:,.0f} ft; limit at {at:,.0f} ft (FG − {so['surge_margin']:g} = {lim:.2f} ppg, MW {mw:.2f}).")
            else:
                ev = tx(f"Model swab ({si.get('string_name') or 'string bor'}, closed-end, PV {r.pv:g}/YP {r.yp:g}): kecepatan POOH maks {vm:.0f} ft/menit "
                        f"saat bit di {md_a[j]:,.0f} ft; batas di {at:,.0f} ft (PP + {so['swab_margin']:g} = {lim:.2f} ppg, MW {mw:.2f}).",
                        f"Swab model ({si.get('string_name') or 'drill string'}, closed-end, PV {r.pv:g}/YP {r.yp:g}): max POOH speed {vm:.0f} ft/min "
                        f"with the bit at {md_a[j]:,.0f} ft; limit at {at:,.0f} ft (PP + {so['swab_margin']:g} = {lim:.2f} ppg, MW {mw:.2f}).")
            lvl = "WARNING" if vm < o[typ + "_warn_fpm"] else "ADVISORY"
            alerts.append(_al(typ, lvl, max(shoe, z["a"] - step / 2), min(td, z["b"] + step / 2), ev,
                              R[typ].format(v=f"{vm:.0f}", s=sec_t, L=f"{L:.0f}"), mag=(o[typ + "_adv_fpm"] - vm) / 20))
    if "md" in out:
        tracks["surge"] = out


def suggestions(shoe: float, td: float, mw: float | None, zones: list[dict], wiper: list[dict], o: dict, en: bool = False) -> dict:
    """Isi awal kotak wiper trip / mud conditioning / break circulation (bisa diedit)."""
    avoid = [z for z in zones if z["type"] in ("diff", "undergauge")]
    pts = []
    m = math.ceil(shoe / 10) * 10
    while m < td - 100:
        for z in avoid:
            if z["a"] - 50 <= m <= z["b"]:
                m = max(math.floor((z["a"] - 100) / 10) * 10, pts[-1] + 200 if pts else shoe)
        if not pts or m > pts[-1]:
            pts.append(m)
        m += o["break_circ_ft"]
    at = ', ~'.join(f'{p:,.0f}' for p in pts)
    bc = [f"Break circulation every ±{o['break_circ_ft']:,.0f} ft (~{at} ft); adjust to hole conditions." if en else
          f"Break circulation tiap ±{o['break_circ_ft']:,.0f} ft (~{at} ft); bisa disesuaikan kondisi sumur."]
    for z in avoid:
        bc.append(f"Avoid BC in {z['title'].lower()} ({z['a']:,}–{z['b']:,} ft): differential sticking risk." if en else
                  f"Hindari BC di {z['title'].lower()} ({z['a']:,}–{z['b']:,} ft): risiko differential sticking.")
    bc.append("Fill up every 3 joints." if en else "Fill up tiap 3 joint.")
    if wiper:
        def amt(x):   # overpull / set-down = puncak − baseline (klb)
            v, b = x.get("value"), x.get("baseline")
            return (v - b) if v is not None and b is not None else 0.0
        top = sorted((x for x in wiper if x.get("md")), key=lambda x: -amt(x))[:3]
        unit = lambda x: "klb overpull" if x["detector"] == "overpull" else "klb set-down"
        tight = "; ".join(f"{amt(x):.0f} {unit(x)} @ {x['md']:,.0f} ft" for x in top)
        tight = f"Detected after TD ({len(wiper)} events), largest: {tight}." if en else f"Terdeteksi setelah TD ({len(wiper)} kejadian), terbesar: {tight}."
    else:
        tight = "No overpull / tag detected after TD in the available data." if en else "Tidak ada overpull / tag terdeteksi setelah TD pada data yang tersedia."
    mud = (f"Current MW {mw:.1f} ppg." if en else f"MW saat ini {mw:.1f} ppg.") if mw else ""
    return {"tight_spot": tight, "mud": mud, "break_circ": "\n".join(bc), "break_points": pts}


def default_casing(hole: float | None) -> str:
    if not hole:
        return ""
    k = min(CASING_FOR_HOLE, key=lambda h: abs(h - hole))
    return CASING_FOR_HOLE[k] if abs(k - hole) < 0.6 else ""


def iso(t) -> str | None:
    return t.isoformat() if isinstance(t, (datetime, pd.Timestamp)) else t


def ecd_factor(drill: pd.DataFrame, si: dict, shoe: float, td: float, bit: float, tvd_at) -> dict | None:
    """Klien 19 Des: faktor kalibrasi gesekan annulus = median (ECD terukur − MW) / ΔECD model drill string, dari data
    bor section ini (bit di dasar, pompa jalan, per 5 ft). KOTABATAK 8,5": ΔECD terukur 0,75–0,90 vs model 0,92–1,01
    → ×0,85. Dibatasi 0,5–1,5; minimal 30 titik di bawah shoe + 100 ft; MW dari tabel MW per kedalaman."""
    from . import hydraulics as hy   # noqa: PLC0415
    if not si.get("string") or drill is None or not len(drill) or not {"md", "ecd", "flow"} <= set(drill):
        return None
    mt = si.get("mw_tab")
    if mt is None or not len(mt):
        return None
    x = drill[["md", "ecd", "flow"]].dropna()
    x = x[(x["md"] > shoe + 100) & (x["md"] <= td) & (x["flow"] > 200)]
    if len(x) < 30:
        return None
    mt = mt.dropna(subset=["md", "mw"]).sort_values("md")
    x = x.assign(mw=np.interp(x["md"], mt["md"].astype(float), mt["mw"].astype(float)), tvd=tvd_at(x["md"].to_numpy(float)))
    x = x[(x["ecd"] > x["mw"] - 0.1) & (x["ecd"] < x["mw"] + 3)]
    if len(x) < 30:
        return None
    r, cid, cache = si["rheo"], si["casing_id"], {}

    def model(q, m, w):
        k = (int(round(q / 10)) * 10, int(round(m / 20)) * 20, round(w, 1))
        if k not in cache:
            cache[k] = hy.annular_loss(k[0], k[1], k[2], r, bit, cid, shoe, si["string"])[0]
        return cache[k]
    dm = np.array([model(q, m, w) for q, m, w in zip(x["flow"], x["md"], x["mw"])]) / (0.052 * x["tvd"].to_numpy(float))
    ok = dm > 0.1
    if ok.sum() < 30:
        return None
    meas = (x["ecd"] - x["mw"]).to_numpy(float)[ok]
    f = float(np.median(meas / dm[ok]))
    return {"f": round(float(np.clip(f, 0.5, 1.5)), 2), "raw": round(f, 2), "n": int(ok.sum()), "q": round(float(x["flow"].median())),
            "meas": round(float(np.median(meas)), 2), "model": round(float(np.median(dm[ok])), 2), "string": si.get("string_name")}


def pump_check(d, tv, pp, fg, sfg, mw, shoe, td, bit, si: dict, act: list[dict], o: dict, tracks: dict, alerts: list, stats: dict, tx, R,
               cal: dict | None = None) -> None:
    """Jendela pompa aman per posisi shoe casing (klien 19 Des).
    ECD(x, q) = MW + APL annulus dari x ke permukaan / (0,052 · TVD x), casing di lubang (OD casing, string penuh).
      flow maks  = flow terbesar dengan ECD ≤ FG min − margin di seluruh open hole di atas shoe casing
      flow min   = flow terkecil dengan ECD ≥ SFG di seluruh open hole (tekanan menahan dinding); None = tidak tercapai
    SPP = APL + kehilangan di luar annulus (surface, dalam casing, float) = c · q^1,8, c dikalibrasi dari SPP aktual run
    casing (bagian atas open hole; SPP naik di atas itu dianggap restriksi di annulus — konservatif)."""
    from . import hydraulics as hy   # noqa: PLC0415
    od = si.get("casing_od")
    if not od or od >= bit - 0.1:
        return
    r, cid, m = si["rheo"], si["casing_id"], o["pump_fg_margin"]
    string = ((si.get("casing_label") or "casing", float(od), None, None, o["joint_ft"]),)
    step = 20.0
    x = np.arange(math.ceil(shoe / step) * step, td + 1e-6, step)
    if len(x) < 2:
        return
    tvx = np.interp(x, d, tv)
    qs = np.arange(0.0, 801.0, 10.0)
    f = cal["f"] if cal else 1.0      # kalibrasi dari ECD terukur saat bor (ecd_factor)
    apl = f * np.array([[hy.annular_loss(q, z, mw, r, bit, cid, shoe, string)[0] if q else 0.0 for q in qs] for z in x])
    ecd = mw + apl / (0.052 * tvx[:, None])
    fgx = np.interp(x, d, np.where(np.isfinite(fg), fg, np.nan))
    sfgx = np.interp(x, d, np.where(np.isfinite(sfg), sfg, np.nan))
    v_hi = np.where(np.isfinite(fgx)[:, None], ecd - (fgx[:, None] - m), -np.inf)
    v_lo = np.where(np.isfinite(sfgx)[:, None], sfgx[:, None] - ecd, -np.inf)
    m_hi = np.maximum.accumulate(v_hi, axis=0)      # posisi shoe casing z: open hole shoe … z
    m_lo = np.maximum.accumulate(v_lo, axis=0)

    def first(mask_row, last=False):
        i = np.where(mask_row)[0]
        return None if not len(i) else float(qs[i[-1] if last else i[0]])
    qmax = [first(m_hi[k] <= 0, last=True) for k in range(len(x))]
    qmin = [first(m_lo[k] <= 0) for k in range(len(x))]

    # kalibrasi kehilangan tekanan di luar annulus dari SPP aktual (run casing, flow > 100 gpm)
    c = None
    pts = pd.DataFrame(act)
    if len(pts) and {"md", "q", "spp"} <= set(pts):
        pts = pts.dropna(subset=["md", "q", "spp"])
        pts = pts[(pts["q"] > 100) & (pts["spp"] > 50)].copy()
    if len(pts):
        pts["apl"] = [float(np.interp(z, x, apl[:, min(int(round(q / 10)), len(qs) - 1)])) if z >= x[0] else
                      f * hy.annular_loss(float(q), float(z), mw, r, bit, cid, shoe, string)[0] for z, q in zip(pts["md"], pts["q"])]
        ratio = (pts["spp"] - pts["apl"]) / pts["q"] ** 1.8
        top = pts["md"] <= shoe + 0.3 * (td - shoe)
        base = ratio[top] if int(top.sum()) >= 10 else ratio
        c = float(np.clip(base.quantile(0.5 if int(top.sum()) >= 10 else 0.25), 0, None)) if len(base) else None
    na = (lambda q: c * np.asarray(q, float) ** 1.8) if c is not None else (lambda q: np.zeros(np.shape(q)))
    spp_est = apl + na(qs)[None, :]
    lim = o.get("spp_limit") or 0
    q_lim = [first(spp_est[k] <= lim, last=True) if lim and c is not None else None for k in range(len(x))]

    def at(k, q):
        j = min(int(round((q or 0) / 10)), len(qs) - 1)
        return j

    rows = []
    for k, z in enumerate(x):
        oh = slice(0, k + 1)
        hi = np.nanmin(fgx[oh]) - m if np.isfinite(fgx[oh]).any() else np.nan
        lo = np.nanmax(sfgx[oh]) if np.isfinite(sfgx[oh]).any() else np.nan
        ql = q_lim[k]
        rows.append({"md": float(z), "qmin": qmin[k], "qmax": qmax[k], "q_lim": ql,
                     "ecd_lo": _f(lo, 2), "ecd_hi": _f(hi, 2),
                     "psi_lo": _f(max(lo - mw, 0) * 0.052 * tvx[k], 0) if np.isfinite(lo) else None,
                     "psi_hi": _f((hi - mw) * 0.052 * tvx[k], 0) if np.isfinite(hi) else None,
                     "spp_qmax": _f(spp_est[k, at(k, qmax[k])], 0) if qmax[k] is not None and c is not None else None,
                     "ecd_lim": _f(np.nanmax(ecd[oh, at(k, ql)] - (fgx[oh] - m)), 2) if ql is not None and np.isfinite(fgx[oh]).any() else None})

    # titik aktual: margin model (flow aktual) dan margin bila SPP di atas model (restriksi / pack-off) seluruhnya di annulus
    act_out = []
    if len(pts) and c is not None:
        pts["exc"] = (pts["spp"] - pts["apl"] - na(pts["q"])).clip(lower=0)
        pts["bin"] = (pts["md"] // 10) * 10
        pts["qb"] = (pts["q"] // 25) * 25
        g = pts.groupby(["bin", "qb"]).agg(md=("md", "median"), q=("q", "median"), spp=("spp", "median"), apl=("apl", "median"),
                                           exc=("exc", "median"), n=("q", "size")).reset_index()
        for rr in g.itertuples():
            k = int(np.clip(np.searchsorted(x, rr.md - 1e-6, side="left"), 0, len(x) - 1))   # titik grid ≥ shoe casing (konservatif)
            mg = mx = None
            if rr.md >= shoe and np.isfinite(fgx[:k + 1]).any():
                e = ecd[:k + 1, at(k, rr.q)]
                mg = _f(np.nanmin((fgx[:k + 1] - m) - e), 2)
                mx = _f(np.nanmin((fgx[:k + 1] - m) - e - rr.exc / (0.052 * tvx[:k + 1])), 2)
            act_out.append({"md": round(rr.md), "q": _f(rr.q, 0), "spp": _f(rr.spp, 0), "exc": _f(rr.exc, 0), "margin": mg, "margin_exc": mx,
                            "over": bool(mg is not None and mg < 0), "risk": bool(mx is not None and mx < 0), "n": int(rr.n)})
    # klien 19 Des: profil ECD washdown per flow (300 / 400 / 600 gpm) di sepanjang open hole vs PP / SFG / FG min.
    # ECD di kedalaman x hanya bergantung pada annulus di atas x → sama untuk setiap posisi shoe casing di bawah x.
    prof = []
    ppx = np.interp(x, d, np.where(np.isfinite(pp), pp, np.nan)) if pp is not None else np.full(len(x), np.nan)
    for q in [o.get(k) for k in ("pump_q1", "pump_q2", "pump_q3")]:
        if not q or q <= 0 or q > qs[-1]:
            continue
        j = int(round(q / 10))
        e = ecd[:, j]
        mg = (fgx - m) - e
        lo = e - sfgx
        fin = np.isfinite(mg)
        k = int(np.nanargmin(np.where(fin, mg, np.inf))) if fin.any() else None
        prof.append({"q": float(q), "ecd": [_f(v, 2) for v in e],
                     "ecd_max": _f(float(np.nanmax(e)), 2),
                     "fg_margin": _f(mg[k], 2) if k is not None else None, "fg_md": round(float(x[k])) if k is not None else None,
                     "fg_over_from": round(float(x[np.argmax(fin & (mg < 0))])) if (fin & (mg < 0)).any() else None,
                     "below_sfg": bool((np.isfinite(lo) & (lo < 0)).any()),
                     "below_pp": bool((np.isfinite(ppx) & (e < ppx)).any())})
    tracks["pump"] = {"cal": cal, "x": x.tolist(), "prof": prof, "rows": rows, "act": act_out, "c": c, "spp_limit": lim or None, "margin": m, "pv": r.pv, "yp": r.yp,
                      "casing": si.get("casing_label")}

    # alert: flow aman maks < batas minimum, atau batas SPP rig melewati FG
    qmx = np.array([np.nan if v is None else v for v in qmax], float)
    qlm = np.array([np.nan if v is None else v for v in q_lim], float)
    narrow = np.isfinite(qmx) & (qmx < o["pump_min_gpm"]) | ~np.isfinite(qmx)
    loose = np.isfinite(qlm) & np.isfinite(qmx) & (qlm > qmx + 5)
    ok_any = narrow | loose
    if ok_any.any():
        stats["pump"] = {"qmax_min": _f(np.nanmin(qmx), 0) if np.isfinite(qmx).any() else 0,
                         "md": round(float(x[int(np.nanargmin(np.where(np.isfinite(qmx), qmx, -1)))])), "c": c}
    for z in [(z, True) for z in cluster(intervals(x, narrow, 0, step * 1.5), step * 2)] + \
             [(z, False) for z in cluster(intervals(x, loose & ~narrow, 0, step * 1.5), step * 2)]:
        z, nar = z
        ii = (x >= z["a"] - 1e-6) & (x <= z["b"] + 1e-6)
        q_lo = np.nanmin(np.where(np.isfinite(qmx[ii]), qmx[ii], 0))
        qz = np.where(np.isfinite(qmx[ii]), qmx[ii], 0)
        k = np.where(ii)[0][int(np.argmin(qz)) if nar else int(np.argsort(qz)[len(qz) // 2])]   # sempit: terburuk; SPP: tipikal
        q_lo = qmx[k] if np.isfinite(qmx[k]) else 0.0
        row = rows[k]
        n_over = sum(1 for p in act_out if p["over"] and z["a"] - step <= p["md"] <= z["b"] + step)
        n_risk = sum(1 for p in act_out if p["risk"] and not p["over"] and z["a"] - step <= p["md"] <= z["b"] + step)
        sl = (tx(f" Batas SPP rig {lim:,.0f} psi ≈ {row['q_lim']:.0f} gpm (ECD sampai {row['ecd_lim']:+.2f} ppg dari FG min − {m:g}): tidak cukup melindungi.",
                 f" Rig SPP limit {lim:,.0f} psi ≈ {row['q_lim']:.0f} gpm (ECD up to {row['ecd_lim']:+.2f} ppg vs FG min − {m:g}): not protective enough.")
              if row["q_lim"] is not None and row["ecd_lim"] is not None and row["ecd_lim"] > 0 else "")
        sp = f" (SPP ≈ {row['spp_qmax']:,.0f} psi)" if row["spp_qmax"] is not None else ""
        gap = row["qmin"] is not None and row["qmax"] is not None and row["qmin"] > row["qmax"]
        sp += tx(f"; flow untuk ECD ≥ SFG ({row['qmin']:.0f} gpm) sudah melewati FG — tidak ada flow yang memenuhi keduanya",
                 f"; the flow needed for ECD ≥ SFG ({row['qmin']:.0f} gpm) already exceeds FG — no flow satisfies both") if gap else ""
        cf = tx(f", ×{f:g} dari ECD terukur saat bor", f", ×{f:g} from measured drilling ECD") if cal else ""
        ev = tx(f"Model hidraulik (casing {si.get('casing_label') or ''} di lubang {bit:g}\", PV {r.pv:g}/YP {r.yp:g}{cf}): dengan shoe casing di {row['md']:,.0f} ft "
                f"ECD harus {row['ecd_lo'] or mw:.2f}–{row['ecd_hi']:.2f} ppg (SFG … FG min − {m:g}); flow aman maks {q_lo:.0f} gpm{sp}.{sl}"
                + (f" {n_over} titik washdown aktual melewati batas." if n_over else "")
                + (f" {n_risk} titik lain melewati batas bila SPP di atas model (restriksi / pack-off) ada di annulus." if n_risk else ""),
                f"Hydraulic model (casing {si.get('casing_label') or ''} in {bit:g}\" hole, PV {r.pv:g}/YP {r.yp:g}{cf}): with the casing shoe at {row['md']:,.0f} ft "
                f"ECD must stay {row['ecd_lo'] or mw:.2f}–{row['ecd_hi']:.2f} ppg (SFG … FG min − {m:g}); max safe flow {q_lo:.0f} gpm{sp}.{sl}"
                + (f" {n_over} actual washdown points exceed the limit." if n_over else "")
                + (f" {n_risk} more exceed it if the SPP above model (restriction / pack-off) is in the annulus." if n_risk else ""))
        lvl = "WARNING" if (nar or n_over) else "ADVISORY"
        alerts.append(_al("pump_window", lvl, max(shoe, z["a"] - step / 2), min(td, z["b"] + step / 2), ev, R["pump_window"],
                          mag=(o["pump_min_gpm"] - q_lo) / 50 + n_over / 3))
