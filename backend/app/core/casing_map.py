"""Casing Alert Map: analisa persiapan RIH casing di lubang yang sudah dibor (klien 9 Des, pengganti Studi Kasus Rathole).

Mengikuti dua tool HTML RTO PASOPATI ("RIH Casing Alert Map Generator" OH-log dan versi PP/FG) dan contoh PDSI 54.2:
  * open hole = shoe casing terakhir → TD; zona bahaya terdeteksi otomatis (maks 4), bisa diedit dan diberi rekomendasi.
  * OH log (GR + caliper, bila di-upload): washout (caliper > bit + 1 in), undergauge (caliper < bit − 0,1 in; "sands"
    bila mayoritas GR < 75 API), caliper invalid (≤ 6 in, pad tertutup).
  * PP/FG/SFG (Rec 03 approved) vs MW: depleted sands (ΔP = 0,052·(MW − PP)·TVD > 1.000 psi, differential sticking),
    shale collapse (SFG > MW − margin), loss risk (FG − MW < 1,5 ppg; surge saat RIH casing).
  * IROP (Rec 01/02 berbasis depth, pengganti steering sheet): hard formation bila ROP < 40 ft/jam.
  * Tambahan dari sistem ini: indikasi saat pengeboran section (pack-off, torque, overpull, tag) per kedalaman, dan
    overpull/tag setelah TD (wiper trip) untuk kotak "Tight spot / overpull".
Semua ambang = DEFAULTS (sama dengan tool klien) dan bisa diubah per analisa. Hasil adalah usulan untuk ditinjau RTO,
bukan keputusan operasi.
"""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np
import pandas as pd

DEFAULTS = {
    "sand_gr": 75.0, "shale_gr": 105.0,          # API
    "ug_margin": 0.1, "wo_margin": 1.0,          # in, terhadap bit
    "invalid_cal": 6.0,                          # in; caliper ≤ ini = pad tertutup / tidak valid
    "slow_rop": 40.0,                            # ft/jam
    "dp_limit": 1000.0,                          # psi overbalance → depleted / differential sticking
    "collapse_margin": 0.0,                      # ppg; SFG > MW − margin
    "loss_margin": 1.5,                          # ppg; FG − MW < margin
    "cluster_gap": 150.0, "min_zone": 50.0,      # ft
    "break_circ_ft": 1000.0,                     # jarak usulan break circulation
}
TYPES = {   # urutan = prioritas pengisian 4 zona; warna mengikuti tool klien
    "diff": ("Depleted sands", "D9822B"),
    "undergauge": ("Undergauge sands", "7E57C2"),
    "washout": ("Washed-out shale", "5B7A99"),
    "collapse": ("Shale collapse risk", "8A6D3B"),
    "loss": ("Loss risk (low FG)", "C62828"),
    "slow": ("Hard formation", "E53935"),
    "drilling": ("Hole problem while drilling", "1AA39A"),
}
MAX_ZONES = 4
HOLE_DETECTORS = ("packoff", "torque", "overpull", "tag")   # indikasi kondisi lubang yang relevan untuk RIH casing
GR_PREFS = ["GGCE", "GRGC", "GR", "GRC", "GRD", "GAPI", "SGR", "CGR", "HGR", "ECGR", "GR_EDTC", "GRS"]
CAL_PREFS = ["CLDC", "CALI", "CAL", "HCAL", "C1", "CALX", "DCAL", "CALS", "LCAL", "CAL1", "CALIPER"]
# casing yang umum dijalankan di tiap ukuran lubang (in)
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
def parse_oh_log(content: bytes, filename: str) -> dict:
    """LAS wireline: kolom depth + GR + caliper. Depth meter dikonversi ke ft. Disimpan per 0,5 ft."""
    from ..ingest.parser import parse_las, _to_num   # noqa: PLC0415
    pt = parse_las(content, filename)
    raw = pt.raw
    names = {c.mnem.upper(): n for c, n in zip(pt.curves, raw.columns)}
    units = {c.mnem.upper(): (c.unit or "").upper() for c in pt.curves}
    dname = pt.curves[0].mnem.upper()
    pick = lambda prefs: next((p for p in prefs if p in names), None)
    gr, cal = pick(GR_PREFS), pick(CAL_PREFS)
    if cal is None:
        cal = next((m for m in names if m.startswith("CAL") or m.startswith("HCAL")), None)
    if gr is None:
        gr = next((m for m in names if "GR" in m), None)
    if cal is None and gr is None:
        raise ValueError(f"Tidak ada kurva GR / caliper. Kurva di file: {', '.join(names)}")
    d = _to_num(raw[names[dname]])
    if units.get(dname, "") in ("M", "METER", "METRE", "MTR"):
        d = d * 3.28084
    df = pd.DataFrame({"md": d, "gr": _to_num(raw[names[gr]]) if gr else np.nan,
                       "cal": _to_num(raw[names[cal]]) if cal else np.nan}).dropna(subset=["md"])
    if units.get(cal or "", "") in ("MM",):
        df["cal"] = df["cal"] / 25.4
    elif units.get(cal or "", "") in ("CM",):
        df["cal"] = df["cal"] / 2.54
    df = df[(df["md"] > 0)].sort_values("md")
    df["md"] = (df["md"] * 2).round() / 2
    df = df.groupby("md", as_index=False).mean()
    if df.empty:
        raise ValueError("File log tidak berisi data")
    return {"md": [round(x, 1) for x in df["md"]], "gr": [_f(x, 1) for x in df["gr"]], "cal": [_f(x, 2) for x in df["cal"]],
            "gr_curve": gr, "cal_curve": cal, "md_min": float(df["md"].min()), "md_max": float(df["md"].max())}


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
def analyze(*, shoe: float, td: float, bit: float, mw: float | None, survey: pd.DataFrame, ppfg: pd.DataFrame,
            rop: pd.DataFrame, log: dict | None, detections: list[dict], wiper: list[dict], opt: dict | None = None,
            vs_az: float | None = None) -> dict:
    o = {**DEFAULTS, **{k: v for k, v in (opt or {}).items() if v is not None}}
    traj, vs_az = trajectory(survey, vs_az)
    tvd_at = (lambda m: np.interp(m, traj["md"], traj["tvd"])) if len(traj) > 1 else (lambda m: np.asarray(m, float))
    d = np.arange(math.ceil(shoe + 2), math.floor(td) + 1, 2.0)
    tracks: dict = {"md": d.tolist()}
    cand: list[dict] = []
    stats: dict = {}

    # --- PP / FG / SFG (Rec 03 memakai MD)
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
                cand.append({"type": "diff", "a": z["a"], "b": z["b"],
                             "desc": f"PP turun ke {np.nanmin(pp[ii]):.1f} ppg, ΔP sampai {round(np.nanmax(dp[ii]), -1):,.0f} psi. Risiko differential sticking."})
            for z in _zones_from(d, np.isfinite(sfg) & (sfg > mw - o["collapse_margin"]), o):
                ii = (d >= z["a"]) & (d <= z["b"])
                cand.append({"type": "collapse", "a": z["a"], "b": z["b"],
                             "desc": f"SFG sampai {np.nanmax(sfg[ii]):.1f} ppg vs MW {mw:.1f} ppg. Tight hole / cavings mungkin."})
            for z in _zones_from(d, np.isfinite(fg) & (fg - mw < o["loss_margin"]), o):
                ii = (d >= z["a"]) & (d <= z["b"])
                lo = np.nanmin(fg[ii])
                cand.append({"type": "loss", "a": z["a"], "b": z["b"],
                             "desc": f"FG turun ke {lo:.1f} ppg, {lo - mw:.1f} ppg di atas MW. Surge bisa memicu loss."})
            stats.update({"pp_min": _f(np.nanmin(pp), 1) if np.isfinite(pp).any() else None,
                          "dp_max": _f(np.nanmax(dp), 0) if np.isfinite(dp).any() else None,
                          "fg_min": _f(np.nanmin(fg), 1) if np.isfinite(fg).any() else None,
                          "sfg_max": _f(np.nanmax(sfg), 1) if np.isfinite(sfg).any() else None})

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
                         "ug_cut": ug_cut, "wo_cut": wo_cut,
                         "invalid": intervals(lm, np.isfinite(c_raw) & (c_raw <= o["invalid_cal"]), 1, 10)}
        if np.isfinite(c).any():
            for z in cluster(intervals(lm, c > wo_cut, 5, 5), o["cluster_gap"]):
                if z["b"] - z["a"] < o["min_zone"]:
                    continue
                ii = (lm >= z["a"]) & (lm <= z["b"])
                med_gr = np.nanmedian(g[ii]) if np.isfinite(g[ii]).any() else np.nan
                cand.append({"type": "washout", "a": z["a"], "b": z["b"],
                             "title": "Washed-out shale" if med_gr > o["sand_gr"] else "Washout",
                             "desc": f"Caliper {wo_cut:.1f}–{np.nanmax(c[ii]):.1f} in. Ledges mungkin."})
            for z in cluster(intervals(lm, c < ug_cut, 3, 5), o["cluster_gap"]):
                if z["b"] - z["a"] < o["min_zone"]:
                    continue
                ii = (lm >= z["a"]) & (lm <= z["b"]) & (c < ug_cut)
                sand = float(np.mean(g[ii] < o["sand_gr"])) if ii.any() else 0.0
                mn = np.nanpercentile(c[ii], 2) if ii.any() else ug_cut
                cand.append({"type": "undergauge", "a": z["a"], "b": z["b"],
                             "title": "Undergauge sands" if sand >= 0.5 else "Undergauge hole",
                             "desc": f"{'Sands' if sand >= 0.5 else 'Lubang'} {mn:.1f}–{ug_cut:.1f} in. Tight spot / risiko differential sticking."})

    # --- IROP (ROP per kedalaman dari data Navita)
    if not rop.empty and len(d):
        r = rop[(rop["md"] > shoe) & (rop["md"] <= td)]
        tracks["rop"] = {"md": r["md"].tolist(), "rop": [_f(x, 0) for x in r["rop"]]}
        slow = r[r["rop"] < o["slow_rop"]]
        if len(slow):
            cl = sorted(cluster([[m - 2.5, m + 2.5] for m in slow["md"]], 20), key=lambda z: z["b"] - z["a"], reverse=True)
            for z in cl[:3]:
                if z["b"] - z["a"] < o["min_zone"] / 2:
                    continue
                rr = r[(r["md"] >= z["a"]) & (r["md"] <= z["b"])]["rop"]
                cand.append({"type": "slow", "a": z["a"], "b": z["b"],
                             "desc": f"IROP {rr.min():.0f}–{rr.median():.0f} ft/jam (median)."})

    # --- indikasi kondisi lubang saat pengeboran section (sistem ini): hanya pack-off, torque, overpull, tag
    dd = [x for x in detections if x.get("md") is not None and shoe <= x["md"] <= td and x.get("detector") in HOLE_DETECTORS]
    tracks["events"] = [{"md": round(x["md"]), "label": x["label"], "level": x["level"], "time": x["start"],
                         "detector": x.get("detector")} for x in dd]
    strong = [x for x in dd if x["level"] in ("WARNING", "CRITICAL")]
    if strong:
        for z in cluster([[x["md"] - 15, x["md"] + 15] for x in strong], 50):
            ev = [x for x in strong if z["a"] <= x["md"] <= z["b"]]
            if len(ev) < 2:
                continue
            labels = pd.Series([x["label"] for x in ev]).value_counts()
            cand.append({"type": "drilling", "a": z["a"], "b": z["b"],
                         "desc": f"{len(ev)} indikasi saat bor: " + ", ".join(f"{k} ({v}×)" for k, v in labels.head(3).items()) + "."})

    # --- pilih maks 4: zona terbesar tiap tipe, urut prioritas
    by: dict[str, list] = {}
    for z in cand:
        by.setdefault(z["type"], []).append(z)
    firsts = [sorted(v, key=lambda z: z["b"] - z["a"], reverse=True)[0] for v in by.values()]
    order = list(TYPES)
    zones = sorted(firsts, key=lambda z: order.index(z["type"]))[:MAX_ZONES]
    zones.sort(key=lambda z: z["a"])
    for z in zones:
        z["a"], z["b"] = round(z["a"]), round(z["b"])
        z["title"] = z.get("title") or TYPES[z["type"]][0]
        z["color"] = TYPES[z["type"]][1]
        z["rec"] = ""
    others = [{**z, "a": round(z["a"]), "b": round(z["b"]), "title": z.get("title") or TYPES[z["type"]][0],
               "color": TYPES[z["type"]][1]} for z in cand if z not in zones]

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

    return {"opt": o, "shoe": shoe, "td": td, "bit": bit, "mw": mw, "tracks": tracks, "zones": zones, "other_zones": others,
            "schematic": sch, "stats": stats, "suggest": suggestions(shoe, td, mw, zones, wiper, o)}


def suggestions(shoe: float, td: float, mw: float | None, zones: list[dict], wiper: list[dict], o: dict) -> dict:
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
    bc = [f"Break circulation tiap ±{o['break_circ_ft']:,.0f} ft (~{', ~'.join(f'{p:,.0f}' for p in pts)} ft); bisa disesuaikan kondisi sumur."]
    for z in avoid:
        bc.append(f"Hindari BC di {z['title'].lower()} ({z['a']:,}–{z['b']:,} ft): risiko differential sticking.")
    bc.append("Fill up tiap 3 joint.")
    if wiper:
        def amt(x):   # overpull / set-down = puncak − baseline (klb)
            v, b = x.get("value"), x.get("baseline")
            return (v - b) if v is not None and b is not None else 0.0
        top = sorted((x for x in wiper if x.get("md")), key=lambda x: -amt(x))[:3]
        unit = lambda x: "klb overpull" if x["detector"] == "overpull" else "klb WOB"
        tight = "; ".join(f"{amt(x):.0f} {unit(x)} @ {x['md']:,.0f} ft" for x in top)
        tight = f"Terdeteksi setelah TD ({len(wiper)} kejadian), terbesar: {tight}."
    else:
        tight = "Tidak ada overpull / tag terdeteksi setelah TD pada data yang tersedia."
    mud = f"MW saat ini {mw:.1f} ppg." if mw else ""
    return {"tight_spot": tight, "mud": mud, "break_circ": "\n".join(bc), "break_points": pts}


def default_casing(hole: float | None) -> str:
    if not hole:
        return ""
    k = min(CASING_FOR_HOLE, key=lambda h: abs(h - hole))
    return CASING_FOR_HOLE[k] if abs(k - hole) < 0.6 else ""


def iso(t) -> str | None:
    return t.isoformat() if isinstance(t, (datetime, pd.Timestamp)) else t
