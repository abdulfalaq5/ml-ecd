"""Trip performance (trip in / trip out): waktu in-slip & out-of-slip per stand dari hookload dan bit depth.

Prinsip (data surface Rec 01, tanpa kanal slips khusus):
  * In slips  : string digantung di slips → hookload hanya berat block/top drive (±15–30 klb).
  * Out of slips: string tergantung di elevator/top drive → hookload naik ke berat string.
  Ambang in-slip = berat block + `slip_margin_klb`. Berat block = persentil 5 hookload saat bit jauh di atas dasar
  (dihitung per periode), jadi tiap rig/sumur memakai berat blocknya sendiri.

Satu SIKLUS STAND = in-slip (sambung/lepas sambungan) → out-of-slip (stand diturunkan/diangkat, bit bergerak satu stand)
  * TIH: bit bergerak turun (bit depth naik) 1 stand saat out-of-slip.
  * TOH: bit bergerak naik (bit depth turun) 1 stand saat out-of-slip.
  Waktu in-slip = slips terpasang → slips dilepas (connection time). Waktu out-of-slip = slips dilepas → slips
  terpasang lagi (waktu memindahkan satu stand). Siklus = in-slip + out-of-slip.
In-slip lebih lama dari `in_max_s` (mis. flow check, perbaikan, menunggu) tidak masuk median, dicatat sebagai berhenti.

KPI ala laporan SLB / dokumen "RTO Performa Best Practice" (klien, Nov 2026):
  * Siklus per stand/joint = out-of-slip → out-of-slip berikutnya (stand berikutnya dalam trip yang sama).
    Estimated JPH (joint/stand per jam) = 60 / siklus (menit). Garis utama = rolling 5 stand; ringkasan = median.
  * In-slip time & moving time (= out-of-slip) per stand: median dan P25 (makin kecil makin baik).
  * Gross trip speed = kedalaman ditempuh / waktu berlalu (termasuk berhenti) per lokasi (cased / open hole, dari shoe).
  * Target: P75 stand/jam, P25 in-slip, P25 moving, gross ft/jam — diisi manual (Setting 'trip_targets'); bila kosong
    dibandingkan dengan P75/P25 data periode itu sendiri. Crew AM = 06:00–18:00 WIB, PM = sisanya.
  * Mode 'joint' (casing single ±40 ft) memakai rentang gerak 25–50 ft; mode 'stand' (DP double PHR ±62 ft) 55–105 ft.

Trip = rangkaian siklus searah dengan jeda < `trip_gap_min` dan ≥ `trip_min_stands` stand.
Hanya saat bit ≥ `off_bottom_ft` di atas dasar (bukan sambungan saat drilling).
Resolusi: waktu slips butuh data rapat. Sampel > `warn_step_s` detik diberi peringatan, > `max_step_s` tidak dihitung
(PDSI 53.2 rig LAS ±78 detik/sampel, satu sambungan hanya 1–3 menit).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import get_settings

DEFAULTS = {
    # hookload vs depth: sampel dihitung bila bit bergerak > x ft/dtk searah trip. Klien 21 Des (BEKA 0259 TOH 17,5"):
    # cabut pelan median 0,19 ft/dtk → dengan 0,3 hanya 9/18 stand punya pick-up (garis lurus pendek); 0,1 → 18/18,
    # cocok dengan Excel klien (1.355 ft 95,0 vs 95; 828 ft 83,3 vs 83). Bit diam tercatat konstan, jadi 0,1 aman.
    "move_ft_s": 0.1,
    # klien 28 Des (BEKA 0259 TOH 12,25"): rotating weight aktual dari sensor = median hookload saat string berputar
    # off-bottom dan pipa diam (dulu hanya ROT dari Excel T&D)
    "rot_rpm_min": 10.0, "rot_off_ft": 10.0, "rot_still_ft": 2.0, "rot_min_s": 60.0,
    "move_min_n": 3,            # minimal sampel bergerak per stand
    # klien 22 Des (BEKA 0259 TOH 1.059 ft): puncak saat string baru diangkat dari slips (break-over, block 5,5 → 9,5 ft:
    # 66 → 110,9 klb) bukan overpull; pick-up stabil 88–89 klb mulai block ±11 ft. Gerak x ft pertama tiap segmen
    # out-of-slip tidak dihitung untuk pick-up / slack-off dan max / min (cara baca di lapangan)
    "breakover_ft": 6.0,
    # klien 24 Des: pick-up / slack-off dibaca seperti di lapangan, saat block berjalan 6–20 ft (sesudah break-over);
    # median jendela ini = garis pick-up / slack-off. Max / min tetap dari seluruh gerak stand (tight spot bisa di mana saja).
    # Kurang dari move_min_n sampel di jendela → median seluruh gerak stand.
    "pu_win_ft": 20.0,
    "hk_base_n": 5,             # median pick-up / slack-off = median bergulir 5 stand (urut kedalaman) di trip yang sama
    "off_bottom_ft": 100.0,     # bit minimal sejauh ini di atas dasar lubang
    "slip_margin_klb": 15.0,    # ambang in-slip = berat block + x (maks; string ringan memakai ½ berat string)
    "slip_margin_min_klb": 3.0, # batas bawah margin (noise hookload in-slip ±2 klb)
    "string_win_min": 15.0,     # jendela (menit, terpusat) untuk berat string tergantung = P90 hookload
    "stand_min_ft": 45.0,       # gerak bit satu stand (double ±60 ft, triple ±93 ft); 45 = pemisah aman dari single ±31 ft
    "stand_max_ft": 105.0,
    "still_ft": 5.0,            # bit dianggap diam saat in-slip
    "in_min_s": 6.0,
    "in_max_s": 900.0,          # in-slip > 15 mnt = berhenti (flow check, perbaikan, menunggu)
    "out_max_s": 900.0,
    # klien 29 Des (BEKA 0259 TOH 12,25" 28 Des 08:53–13:36): stand dicabut sambil memompa ±850 gpm, 14–48 mnt per stand,
    # sering dalam 2–3 potongan (slips dipasang di tengah stand) → dulu tidak terbaca, grafik "putus" 08:45 → 13:36.
    # Out-of-slip yang sempat memompa boleh sampai x detik; potongan berurutan searah digabung bila jumlahnya satu stand.
    "out_max_pump_s": 3600.0,
    "piece_max_n": 4,           # maksimal potongan per stand
    "trip_gap_min": 45.0,
    "trip_min_stands": 3,          # klien 19 Des: sumur PHR dangkal, 3 stand untuk semua (KOTABATAK / BEKA 00257 / 0259: jumlah trip sama)
    "trip_min_stands_shallow": 3,  # section dangkal (22" BEKA 0259: POOH 502 → 75 ft hanya ±7 stand)
    "shallow_ft": 1500.0,          # trip yang seluruhnya di atas kedalaman ini memakai syarat stand di atas
    "bin_ft": 1000.0,
    "warn_step_s": 10.0,
    "max_step_s": 30.0,
    "gap_s": 60.0,              # data kosong lebih lama dari ini memutus segmen
    "worse_tol_pct": 20.0,      # interpretasi: lebih buruk dari target > x% dianggap menyimpang
}
UNITS = {"stand": {"stand_min_ft": 45.0, "stand_max_ft": 105.0},   # DP/BHA, PHR racking double ±62 ft
         "joint": {"stand_min_ft": 20.0, "stand_max_ft": 44.0}}    # single: casing ±40 ft, DP lay down / pick up ±31 ft
# GW339 1 Des: gerak stand terbaca 50–55 ft (awal segmen terpotong beberapa ft) → dulu terbuang dengan batas 55 ft.
# Gerak kini diukur dari posisi bit saat masih di slips (md0), bukan dari sampel pertama out-of-slip.
SHIFT_AM = (6, 18)              # jam WIB crew AM (klien)
# target manual (Setting 'trip_targets'): per mode × lokasi; None = pakai P75/P25 data periode itu
DEFAULT_TARGETS = {
    "gross_ft_h": 525.0,        # 75% × 700 ft/jam (target PHR, klien 28 Nov 2026)
    "drag_klb": 5.0,            # klien 20 Des: garis slack-off belok / merah bila set-down (drag) ≥ x klb (klien: 5–8)
    "overpull_klb": 5.0,        # idem untuk overpull saat TOH
    "stand": {"cased": {"jph": None, "in_min": None, "move_min": None}, "open": {"jph": None, "in_min": None, "move_min": None}},
    "joint": {"cased": {"jph": None, "in_min": None, "move_min": None}, "open": {"jph": None, "in_min": None, "move_min": None}},
}
LOC_LABEL = {"all": "Semua", "cased": "Cased hole", "open": "Open hole"}


def merge_targets(saved: dict | None) -> dict:
    t = {"gross_ft_h": DEFAULT_TARGETS["gross_ft_h"], "drag_klb": DEFAULT_TARGETS["drag_klb"], "overpull_klb": DEFAULT_TARGETS["overpull_klb"],
         **{u: {l: dict(v) for l, v in DEFAULT_TARGETS[u].items()} for u in UNITS}}
    for k, v in (saved or {}).items():
        if k == "gross_ft_h":
            t[k] = v
        elif k in ("drag_klb", "overpull_klb"):
            if v is not None:
                t[k] = v
        elif k in UNITS and isinstance(v, dict):
            for l, d in v.items():
                if l in t[k] and isinstance(d, dict):
                    t[k][l].update({kk: d[kk] for kk in t[k][l] if kk in d})
    return t


def _q(s: pd.Series, q: float):
    s = s.dropna()
    return None if s.empty else round(float(s.quantile(q)), 2)


def _stats(in_s: pd.Series, out_s: pd.Series) -> dict:
    """Median dan p25–p75 dalam MENIT."""
    i, o = in_s.dropna() / 60, out_s.dropna() / 60
    return {"n_in": int(len(i)), "n_out": int(len(o)),
            "in_med": _q(i, .5), "in_p25": _q(i, .25), "in_p75": _q(i, .75),
            "out_med": _q(o, .5), "out_p25": _q(o, .25), "out_p75": _q(o, .75),
            "cycle_med": round(float(i.median() + o.median()), 2) if len(i) and len(o) else None}


def segments(df: pd.DataFrame, p: dict) -> tuple[pd.DataFrame, dict]:
    """Potong data jadi segmen in-slip / out-of-slip. df: hookload, bit_depth, hole_depth (indeks waktu)."""
    d = df[["hookload", "bit_depth", "hole_depth"]].copy()
    d["flow_in"] = df["flow_in"] if "flow_in" in df else np.nan
    d = d.dropna(subset=["hookload", "bit_depth"])
    if len(d) < 20:
        return pd.DataFrame(), {}
    step = float(d.index.to_series().diff().dt.total_seconds().median())
    hk = d["hookload"].rolling(3, center=True, min_periods=1).median()
    off = (d["hole_depth"] - d["bit_depth"]) >= p["off_bottom_ft"]
    if off.sum() < 20:
        return pd.DataFrame(), {"step_s": step}
    block = float(np.nanpercentile(hk[off], 5))
    # Margin adaptif: string dangkal (BHA + stand pertama) hanya ±3–10 klb di atas block, jadi ambang tetap
    # block + 15 klb membuat stand < ±1.000 ft tidak terbaca (GW339 TIH 16 Nov). Berat string tergantung =
    # P90 hookload di jendela terpusat; margin = ½ berat string, dibatasi [min, slip_margin]. String berat → tetap 15.
    hi = hk.rolling(pd.Timedelta(minutes=p["string_win_min"]), center=True, min_periods=1).quantile(0.9)
    margin = ((hi - block) / 2).clip(lower=p["slip_margin_min_klb"], upper=p["slip_margin_klb"])
    thr = block + margin
    ins = hk < thr
    t = d.index.to_series()
    brk = (ins != ins.shift()) | (t.diff().dt.total_seconds() > p["gap_s"])
    g = brk.cumsum()
    # klien 20 Des (hookload vs depth): hookload hanya saat pipa bergerak searah trip (naik = TOH, turun = TIH);
    # awal angkat dari slips / pengereman tidak ikut, jadi max = overpull dan min = set-down saat jalan
    # bergerak = bit berpindah sebelum DAN sesudah sampel (KOTABATAK 14 Des 19:02:42: hookload 46,6 klb saat slips dipasang,
    # bit masih tercatat turun 0,6 ft dalam 2 dtk → bukan set-down)
    dt = t.diff().dt.total_seconds()
    vb = d["bit_depth"].diff() / dt
    vf = (d["bit_depth"].shift(-1) - d["bit_depth"]) / dt.shift(-1)
    m = p["move_ft_s"]
    trav = (d["bit_depth"] - d["bit_depth"].groupby(g).transform("first")).abs()
    past = trav >= p.get("breakover_ft", 0.0)
    hk_up, hk_dn = hk.where((vb < -m) & (vf < -m) & past), hk.where((vb > m) & (vf > m) & past)
    win = trav <= p.get("pu_win_ft", np.inf)
    grp = d.assign(ins=ins, off=off, hk=hk, t=t, hk_up=hk_up, hk_dn=hk_dn, w_up=hk_up.where(win), w_dn=hk_dn.where(win)).groupby(g)
    seg = pd.DataFrame({
        "a": grp["t"].first(), "b": grp["t"].last(), "ins": grp["ins"].first(),
        "bit0": grp["bit_depth"].first(), "bit1": grp["bit_depth"].last(),
        "bit_rng": grp["bit_depth"].max() - grp["bit_depth"].min(),
        "off": grp["off"].mean() > 0.9, "hk": grp["hk"].median(), "flow": grp["flow_in"].median(), "flow_hi": grp["flow_in"].max(),
        "up_med": grp["hk_up"].median(), "up_max": grp["hk_up"].max(), "up_n": grp["hk_up"].count(),
        "dn_med": grp["hk_dn"].median(), "dn_min": grp["hk_dn"].min(), "dn_n": grp["hk_dn"].count(),
        "wup_med": grp["w_up"].median(), "wup_n": grp["w_up"].count(), "wdn_med": grp["w_dn"].median(), "wdn_n": grp["w_dn"].count(),
    })
    # durasi: sampai sampel pertama segmen berikutnya (bila bersambung), jadi tidak bergantung resolusi
    nxt = seg["a"].shift(-1)
    cont = (nxt - seg["b"]).dt.total_seconds() <= p["gap_s"]
    end = seg["b"].where(~cont, nxt).fillna(seg["b"] + pd.Timedelta(seconds=step))
    seg["dur"] = (end - seg["a"]).dt.total_seconds()
    seg["dbit"] = seg["bit1"] - seg["bit0"]
    seg = seg.reset_index(drop=True)
    return seg, {"step_s": step, "block_klb": round(block, 1), "threshold_klb": round(float(thr[off].max()), 1),
                 "threshold_min_klb": round(float(thr[off].min()), 1)}


def stands(seg: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Satu baris per stand: out-of-slip yang memindahkan bit satu stand, dengan in-slip tepat sebelumnya.
    Stand yang dicabut dalam beberapa potongan (slips dipasang di tengah stand, mis. saat pump out) digabung."""
    if seg.empty:
        return pd.DataFrame()
    prev_bit = seg["bit1"].shift(1)
    joined = (seg["a"] - seg["b"].shift(1)).dt.total_seconds() <= p["gap_s"]
    move = (seg["bit1"] - prev_bit.where(joined, seg["bit0"])).abs()
    # salah satu cukup: gerak dari posisi di slips (awal segmen terpotong) ATAU gerak di dalam segmen (bit depth
    # sempat dikoreksi Navita saat di slips, mis. GW339 1 Des 23:46 2.650 → 2.617 ft)
    rng = (p["stand_min_ft"], p["stand_max_ft"])
    ok_move, ok_seg = move.between(*rng), seg["dbit"].abs().between(*rng)
    fmin = get_settings().flow_min_gpm
    pumped = seg["flow_hi"].fillna(0) > fmin if "flow_hi" in seg else pd.Series(False, index=seg.index)
    lim = pd.Series(np.where(pumped, max(p.get("out_max_pump_s", 0), p["out_max_s"]), p["out_max_s"]), index=seg.index)
    # syarat off-bottom menyaring sambungan saat bor (bit turun satu stand). Gerak NAIK satu stand tidak terjadi saat
    # sambungan bor, jadi stand POOH pertama dari dasar tetap dihitung (BEKA 0259 18 Des: 474 → 418 → 362 ft hilang)
    up = seg["dbit"] < 0
    cand = ~seg["ins"] & (seg["off"] | up)

    def start_md(i: int) -> float:
        """Posisi bit saat masih di slips sebelum segmen i (sampel pertama out-of-slip sudah bergerak)."""
        prev = seg.loc[i - 1] if i - 1 in seg.index else None
        if prev is not None and (seg.at[i, "a"] - prev["b"]).total_seconds() <= p["gap_s"]:
            return float(prev["bit1"])
        return float(seg.at[i, "bit0"])

    def row(idx: list[int], md0: float) -> dict:
        r0, r1 = seg.loc[idx[0]], seg.loc[idx[-1]]
        tih = float(r1["bit1"]) - md0 > 0
        prev = seg.loc[idx[0] - 1] if idx[0] - 1 in seg.index else None
        in_s, stop = None, False
        if prev is not None and prev["ins"] and (prev["off"] or not tih) and prev["bit_rng"] <= p["still_ft"] \
                and (r0["a"] - prev["b"]).total_seconds() <= p["gap_s"]:
            if p["in_min_s"] <= prev["dur"] <= p["in_max_s"]:
                in_s = float(prev["dur"])
            elif prev["dur"] > p["in_max_s"]:
                stop = True
        pc = seg.loc[idx]
        n_mv = pc["dn_n"] if tih else pc["up_n"]
        mv_n = int(n_mv.sum())
        # pick-up / slack-off dibaca di potongan pertama yang cukup sampel bergerak (sesudah sambungan, cara baca lapangan)
        med = None
        for _, r in pc.iterrows():
            if (r["dn_n"] if tih else r["up_n"]) >= p["move_min_n"]:
                w_ok = (r["wdn_n"] if tih else r["wup_n"]) >= p["move_min_n"]
                med = (r["wdn_med"] if tih else r["wup_med"]) if w_ok else (r["dn_med"] if tih else r["up_med"])
                break
        mv_ok = med is not None and mv_n >= p["move_min_n"]
        ext = pc["dn_min"].min() if tih else pc["up_max"].max()
        return {"hk_mv": round(float(med), 1) if mv_ok else None,
                "hk_ext": round(float(ext), 1) if mv_ok else None, "hk_n": mv_n,
                "t": r0["a"], "t_in": prev["a"] if in_s is not None else None, "dir": "TIH" if tih else "TOH",
                "md": float(r1["bit1"]), "ft": round(abs(float(r1["bit1"]) - md0), 1), "in_s": in_s,
                "out_s": float(seg.loc[idx[0]:idx[-1], "dur"].sum()), "stop_before": stop,
                "hk": round(float(pc["hk"].median()), 1), "pieces": len(idx),
                "pumping": bool(pc["flow"].notna().any() and pc["flow"].max() > fmin),
                "pumped": bool(pumped.loc[idx].any())}

    rows, pend, md0p = [], None, 0.0
    for i in seg.index[cand]:
        r = seg.loc[i]
        if (ok_move[i] or ok_seg[i]) and r["dur"] <= lim[i]:
            md0 = start_md(i) if ok_move[i] else float(r["bit0"])
            rows.append(row([i], md0))
            pend = None
            continue
        # potongan stand: hanya bersambung bila di antaranya cuma in-slip pendek tanpa jeda data
        if pend is not None:
            mid = seg.loc[pend[-1] + 1:i - 1]
            gaps = (seg.loc[pend[-1] + 1:i, "a"].values - seg.loc[pend[-1]:i - 1, "b"].values) / np.timedelta64(1, "s")
            if not (mid["ins"].all() and (mid["dur"] <= p["in_max_s"]).all() and (gaps <= p["gap_s"]).all()):
                pend = None
        if pend is None:
            pend, md0p = [i], start_md(i)
        else:
            pend.append(i)
        cum = float(r["bit1"]) - md0p
        span = float(seg.loc[pend[0]:i, "dur"].sum())
        same = all(np.sign(seg.at[k, "dbit"]) in (np.sign(cum), 0) or abs(seg.at[k, "dbit"]) <= p["still_ft"] for k in pend)
        # hanya saat memompa (pump out / back ream): dua single DP ±31–40 ft kering tidak boleh terbaca satu stand
        if rng[0] <= abs(cum) <= rng[1] and same and span <= lim.loc[pend].max() and pumped.loc[pend].any() \
                and (seg.loc[pend, "off"].all() or cum < 0):
            rows.append(row(pend, md0p))
            pend = None
        elif abs(cum) >= rng[0] or len(pend) >= p.get("piece_max_n", 4) or span > lim.loc[pend].max() or not same:
            pend, md0p = [i], start_md(i)
    return pd.DataFrame(rows)


def hook_excess(st: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Per trip (urut kedalaman): median pick-up (TOH) / slack-off (TIH) = median bergulir `hk_base_n` stand dari
    hookload saat bergerak; kelebihan per stand: TOH overpull = max − median, TIH set-down = median − min (klb, ≥ 0)."""
    st = st.copy()
    st["hk_base"], st["hk_xs"] = np.nan, np.nan
    if "hk_mv" not in st:
        st["hk_mv"], st["hk_ext"] = np.nan, np.nan
        return st
    for (_tr, d), x in st[st["trip"] >= 0].groupby(["trip", "dir"]):
        x = x.sort_values("md")
        base = pd.to_numeric(x["hk_mv"], errors="coerce").rolling(p["hk_base_n"], center=True, min_periods=2).median()
        ext = pd.to_numeric(x["hk_ext"], errors="coerce")
        st.loc[x.index, "hk_base"] = base
        st.loc[x.index, "hk_xs"] = ((ext - base) if d == "TOH" else (base - ext)).clip(lower=0)
    return st


def hook_top(st: pd.DataFrame, k: int = 5) -> list[dict]:
    """Overpull (TOH) dan set-down (TIH) terbesar per trip."""
    out = []
    for (tr, d), x in st[(st["trip"] >= 0) & st["hk_xs"].notna()].groupby(["trip", "dir"]):
        for r in x.nlargest(k, "hk_xs").itertuples():
            out.append({"trip": int(tr), "dir": d, "md": round(r.md), "t": r.t.isoformat(), "xs": round(float(r.hk_xs), 1),
                        "ext": round(float(r.hk_ext), 1), "base": round(float(r.hk_base), 1), "pumping": bool(r.pumping)})
    return out


def trip_groups(st: pd.DataFrame, p: dict) -> pd.Series:
    """Nomor trip per stand (st terurut waktu); -1 = stand lepas (bukan bagian trip)."""
    # jeda = akhir stand sebelumnya → awal stand ini (dulu awal → awal: stand pump out 48 mnt memutus trip)
    end = st["t"] + pd.to_timedelta(st["out_s"], unit="s")
    gap = (st["t"] - end.shift()).dt.total_seconds() / 60
    g = ((st["dir"] != st["dir"].shift()) | (gap > p["trip_gap_min"])).cumsum()
    n = g.map(g.value_counts())
    deep = g.map(st.groupby(g)["md"].max())
    need = np.where(deep <= p.get("shallow_ft", 0), p.get("trip_min_stands_shallow", p["trip_min_stands"]), p["trip_min_stands"])
    return g.where(n >= need, -1)


def trips(st: pd.DataFrame, p: dict) -> list[dict]:
    """Kelompokkan stand searah berurutan menjadi trip. st terurut waktu dengan kolom 'trip' (trip_groups)."""
    if st.empty:
        return []
    out = []
    for k, s in st.groupby("trip"):
        if k < 0:
            continue
        a = s["t_in"].dropna().min() if s["t_in"].notna().any() else s["t"].iloc[0]
        a = min(a, s["t"].iloc[0])
        b = s["t"].iloc[-1] + pd.Timedelta(seconds=float(s["out_s"].iloc[-1]))
        h = max((b - a).total_seconds() / 3600, 1e-6)
        md0 = float(s["md"].iloc[0] - (s["ft"].iloc[0] if s["dir"].iloc[0] == "TIH" else -s["ft"].iloc[0]))
        md1 = float(s["md"].iloc[-1])
        out.append({"trip": int(k), "dir": s["dir"].iloc[0], "start": a.isoformat(), "end": b.isoformat(), "hours": round(h, 2),
                    "md_from": round(md0), "md_to": round(md1), "stands": int(len(s)),
                    "stands_per_h": round(len(s) / h, 1), "ft_per_h": round(abs(md1 - md0) / h),
                    "ft_per_h_moving": round(float((s["ft"] / (s["out_s"] / 3600)).median())),
                    "stops": int(s["stop_before"].sum()), "pumping_pct": round(100 * float(s["pumping"].mean())),
                    "ft_med": _q(s["ft"], .5), "jph_med": _q(s["jph"], .5), **_stats(s["in_s"], s["out_s"])})
    return out


TRIP_LABELS = {"dp": "DP / BHA", "casing": "Casing / Liner", "cleanout": "Clean-out", "other": "Lainnya"}
CASING_JOINT_FT = (36.0, 44.0)      # casing single ±40 ft; DP single ±31 ft; double ±62 ft
CLEANOUT_PUMP_PCT = 50


def auto_label(trip: dict) -> str:
    """Perkiraan jenis trip dari data surface (bisa diganti manual): TIH per single ±40 ft = casing / liner; pipa dipindahkan
    sambil memompa di ≥ 50% stand = clean-out (wash / ream / pump out); selain itu DP / BHA."""
    if trip["dir"] == "TIH" and CASING_JOINT_FT[0] <= (trip.get("ft_med") or 0) <= CASING_JOINT_FT[1]:
        return "casing"
    return "cleanout" if (trip.get("pumping_pct") or 0) >= CLEANOUT_PUMP_PCT else "dp"


def same_trip(a: dict, b: dict) -> bool:
    """Trip yang sama walau rentang tampilan memotong ujungnya: searah dan tumpang tindih ≥ 50% dari yang lebih pendek."""
    if a["dir"] != b["dir"]:
        return False
    a0, a1, b0, b1 = (pd.Timestamp(x) for x in (a["start"], a["end"], b["start"], b["end"]))
    short = min(a1 - a0, b1 - b0)
    return (min(a1, b1) - max(a0, b0)) >= short * 0.5 and min(a1, b1) > max(a0, b0)


def apply_labels(tr: list[dict], manual: list[dict]) -> list[dict]:
    for t in tr:
        m = next((x for x in manual if same_trip(t, x)), None)
        t["label"], t["label_auto"] = (m["label"] if m else auto_label(t)), m is None
    return tr


def add_cycles(st: pd.DataFrame, p: dict, shoe_md: float | None) -> pd.DataFrame:
    """Siklus out-of-slip → out-of-slip berikutnya, JPH, rolling 5, crew, lokasi. st: kolom 'trip' sudah ada."""
    st = st.copy()
    nxt_t = st.groupby("trip")["t"].shift(-1)
    nxt_stop = st.groupby("trip")["stop_before"].shift(-1).eq(True)
    span = (nxt_t - st["t"]).dt.total_seconds()
    last = st["out_s"] + st["in_s"].fillna(0)
    # waktu berlalu per stand (gross, termasuk berhenti); stand terakhir trip = out-of-slip + in-slip sebelumnya
    st["elapsed_s"] = span.fillna(last)
    out_lim = np.where(st["pumped"].fillna(False).astype(bool), max(p.get("out_max_pump_s", 0), p["out_max_s"]), p["out_max_s"]) \
        if "pumped" in st else p["out_max_s"]
    ok = span.notna() & ~nxt_stop & (span <= p["in_max_s"] + out_lim)
    st["cycle_s"] = span.where(ok)
    st["jph"] = 3600 / st["cycle_s"]
    # klien 18 Des (BDSI 61 POOH 474 → 146 ft): garis mulai dari stand pertama (rata-rata stand yang ada, maks 5),
    # bukan baru di stand ke-3; trip dangkal hanya 6 stand sehingga garis tampak mulai di tengah
    roll = st.groupby("trip")["cycle_s"].transform(lambda c: c.rolling(5, min_periods=1).mean())
    st["jph_roll"] = 3600 / roll
    hour = st["t"].dt.tz_convert(get_settings().display_tz).dt.hour
    st["crew"] = np.where((hour >= SHIFT_AM[0]) & (hour < SHIFT_AM[1]), "AM", "PM")
    st["loc"] = None if not shoe_md else np.where(st["md"] <= shoe_md, "cased", "open")
    return st


def _pct(v, t):
    if v is None or t in (None, 0):
        return None
    return round(100 * (v - t) / t, 1)


def all_target(by_loc: dict, manual: dict) -> dict:
    """Target filter "Semua" (klien 9 Des: target manual cased/open sebelumnya diabaikan di sini). Per metrik: rata-rata
    target cased & open berbobot jumlah stand, target tiap lokasi = manual bila diisi, selain itu P75/P25 data lokasi itu.
    Bila tidak ada target manual sama sekali untuk metrik itu → None (dibandingkan dengan P75/P25 data gabungan)."""
    out = {}
    for k, dk in (("jph", "jph_p75_data"), ("in_min", "in_p25_data"), ("move_min", "move_p25_data")):
        if not any((manual.get(lc) or {}).get(k) is not None for lc in by_loc):
            out[k] = None
            continue
        num = den = 0.0
        for lc, r in by_loc.items():
            v = (manual.get(lc) or {}).get(k)
            v = r.get(dk) if v is None else v
            if v is not None:
                num, den = num + v * r["n"], den + r["n"]
        out[k] = round(num / den, 2) if den else None
    return out


def _select_targets(manual: dict, bench_dir: dict, mode: str) -> tuple[dict, str]:
    """Target per lokasi sesuai mode; None = jatuh ke P75/P25 data periode."""
    empty = {"jph": None, "in_min": None, "move_min": None}
    if mode == "period":
        return {lc: dict(empty) for lc in ("cased", "open")}, "period"
    if mode == "rig":
        return {lc: {k: (bench_dir.get(lc) or {}).get(k) for k in empty} for lc in ("cased", "open")}, "rig"
    return {lc: dict(manual.get(lc) or empty) for lc in ("cased", "open")}, "manual"


def kpi(s: pd.DataFrame, tgt: dict, gross_target: float | None, p: dict, source: str = "manual") -> dict:
    """KPI satu kelompok (arah × lokasi): median, target (manual atau P75/P25 data), selisih %, interpretasi."""
    cyc, ins, mov = s["jph"].dropna(), s["in_s"].dropna() / 60, s["out_s"].dropna() / 60
    elapsed = float(s["elapsed_s"].sum())
    gross = round(float(s["ft"].sum()) / (elapsed / 3600)) if elapsed > 0 else None
    r = {"n": int(len(s)), "jph_med": _q(cyc, .5), "in_med": _q(ins, .5), "move_med": _q(mov, .5), "gross_ft_h": gross,
         "jph_p75_data": _q(cyc, .75), "in_p25_data": _q(ins, .25), "move_p25_data": _q(mov, .25),
         "in_p75": _q(ins, .75), "move_p75": _q(mov, .75), "n_in": int(len(ins)),
         "ft": round(float(s["ft"].sum())), "hours": round(elapsed / 3600, 2)}
    tj, ti, tm = tgt.get("jph"), tgt.get("in_min"), tgt.get("move_min")
    r["target"] = {"jph": tj if tj is not None else r["jph_p75_data"], "in_min": ti if ti is not None else r["in_p25_data"],
                   "move_min": tm if tm is not None else r["move_p25_data"], "gross_ft_h": gross_target,
                   # manual = benar-benar isian manual (acuan rig BUKAN manual: tampilan lama dulu menulisnya "Manual target")
                   "manual": {"jph": source == "manual" and tj is not None, "in_min": source == "manual" and ti is not None,
                              "move_min": source == "manual" and tm is not None, "gross_ft_h": gross_target is not None},
                   "source": {k: (source if v is not None else "period") for k, v in (("jph", tj), ("in_min", ti), ("move_min", tm))}}
    T = r["target"]
    r["vs"] = {"jph": _pct(r["jph_med"], T["jph"]), "in_min": _pct(r["in_med"], T["in_min"]),
               "move_min": _pct(r["move_med"], T["move_min"]), "gross_ft_h": _pct(gross, gross_target)}
    # interpretasi hanya terhadap target MANUAL: median vs P25 data sendiri selalu "lebih buruk" (definisi persentil)
    # interpretasi terhadap target yang tidak berasal dari data periode ini sendiri (manual atau acuan historis rig)
    tol = p["worse_tol_pct"]
    man = {**{k: v != "period" for k, v in T["source"].items()}, "gross_ft_h": T["manual"]["gross_ft_h"]}
    move_hi = man["move_min"] and (r["vs"]["move_min"] or 0) > tol
    in_hi = man["in_min"] and (r["vs"]["in_min"] or 0) > tol
    gross_lo = man["gross_ft_h"] and r["vs"]["gross_ft_h"] is not None and r["vs"]["gross_ft_h"] < 0
    notes = []
    if move_hi:
        notes.append("Moving time di atas target → indikasi drag, restriction, atau batasan surge/swab.")
    if in_hi:
        notes.append("In-slip time di atas target → indikasi crew, handling, atau make-up/break-out.")
    if gross_lo and move_hi:
        notes.append("Gross speed turun dan moving time naik → indikasi kondisi lubang (cek hookload vs depth).")
    elif gross_lo and man["move_min"]:
        notes.append("Gross speed di bawah target sementara moving time normal → bottleneck di proses connection / berhenti.")
    elif gross_lo:
        notes.append("Gross speed di bawah target. Isi target moving time untuk membedakan masalah connection vs kondisi lubang.")
    r["notes"] = notes
    return r


def by_depth(st: pd.DataFrame, p: dict, shoe_md: float | None = None) -> list[dict]:
    if st.empty:
        return []
    b = p["bin_ft"]
    st = st.assign(bin=(st["md"] // b) * b)
    rows = []
    for (d, lo), s in st.groupby(["dir", "bin"]):
        r = {"dir": d, "md_from": int(lo), "md_to": int(lo + b), **_stats(s["in_s"], s["out_s"])}
        if shoe_md:
            r["zone"] = "cased" if lo + b <= shoe_md else ("open hole" if lo >= shoe_md else "campuran")
        rows.append(r)
    return rows


def rot_points(df: pd.DataFrame, p: dict) -> list[dict]:
    """Rotating off-bottom aktual: RPM ≥ rot_rpm_min, bit ≥ rot_off_ft di atas dasar lubang, bit bergerak ≤ rot_still_ft
    dalam 30 dtk; episode beruntun ≥ rot_min_s → satu titik (median hookload, bit, RPM; pumping bila flow > flow_min)."""
    need = {"rpm", "hookload", "bit_depth"}
    if df.empty or not need <= set(df.columns) or df["rpm"].notna().sum() == 0:
        return []
    d = df.dropna(subset=["rpm", "hookload", "bit_depth"])
    if d.empty:
        return []
    hole = d["hole_depth"] if "hole_depth" in d else d["bit_depth"]
    roll = d["bit_depth"].rolling("30s")
    still = (roll.max() - roll.min()) <= p["rot_still_ft"]
    ok = (d["rpm"] >= p["rot_rpm_min"]) & ((hole - d["bit_depth"]) >= p["rot_off_ft"]) & still
    if not ok.any():
        return []
    dt = d.index.to_series().diff().dt.total_seconds().fillna(0)
    grp = ((~ok) | (dt > 30)).cumsum()
    out = []
    fmin = get_settings().flow_min_gpm
    for _, g in d[ok].groupby(grp[ok]):
        if (g.index[-1] - g.index[0]).total_seconds() < p["rot_min_s"]:
            continue
        fl = float(g["flow_in"].median()) if "flow_in" in g and g["flow_in"].notna().any() else None
        out.append({"t": g.index[0].isoformat(), "t1": g.index[-1].isoformat(), "md": round(float(g["bit_depth"].median()), 1),
                    "hk": round(float(g["hookload"].median()), 1), "rpm": round(float(g["rpm"].median())),
                    "min": round((g.index[-1] - g.index[0]).total_seconds() / 60, 1), "pumping": bool(fl is not None and fl > fmin)})
    return out


def analyze(df: pd.DataFrame, params: dict | None = None, shoe_md: float | None = None, max_stands: int = 3000,
            unit: str = "stand", targets: dict | None = None, target_mode: str = "manual", bench=None) -> dict:
    """target_mode: 'manual' (target isian, kosong → P75/P25 data periode), 'rig' (acuan historis rig `bench(unit)`,
    tidak ada → data periode), 'period' (P75/P25 data periode). bench: fungsi unit → hasil trip_bench.benchmark."""
    """Ringkasan trip performance untuk satu periode data (indeks waktu UTC)."""
    if unit == "auto":
        # klien 10 Des (GW339, TOH DP 3,5" per single): pilihan stand tidak menghasilkan trip padahal ada tarikan ±31 ft
        # → otomatis dihitung sebagai single joint. Bila stand menghasilkan trip, tetap stand (peringatan single tetap ada).
        r = analyze(df, params, shoe_md, max_stands, "stand", targets, target_mode, bench)
        if not r.get("n_singles", 0):
            return r
        j = analyze(df, params, shoe_md, max_stands, "joint", targets, target_mode, bench)
        if not j["trips"]:
            return r
        if not r["trips"]:
            j["auto_from"] = "stand"
            return j
        # rentang berisi trip stand DAN single (mis. 7 hari default): tetap stand, sebutkan trip single yang terlewat
        wib = lambda x: pd.Timestamp(x).tz_convert("Asia/Jakarta").strftime("%d/%m %H:%M")
        lst = "; ".join(f"{t['dir']} {wib(t['start'])}–{wib(t['end'])} WIB, {t['md_from']:,.0f}→{t['md_to']:,.0f} ft ({t['stands']} joint)"
                        for t in j["trips"][:5])
        more = f" dan {len(j['trips']) - 5} lainnya" if len(j["trips"]) > 5 else ""
        r["warnings"] = [w for w in r["warnings"] if "single joint" not in w]
        r["warnings"].append(f"Trip single joint juga terdeteksi (tidak masuk hitungan stand): {lst}{more}. "
                             "Klik 'Lihat trip single' atau persempit rentang waktu ke trip tersebut.")
        r["single_trips"] = len(j["trips"])
        return r
    if unit not in UNITS:
        raise ValueError(f"unit harus salah satu dari {list(UNITS)}")
    p = {**DEFAULTS, **UNITS[unit], **(params or {})}
    tg = merge_targets(targets)
    res = {"params": p, "unit": unit, "targets": tg, "warnings": [], "summary": {}, "kpi": {}, "trips": [], "by_depth": [],
           "stands": [], "step_s": None}
    if df.empty:
        res["warnings"].append("Tidak ada data di rentang waktu ini: cek 'Data sumur' di atas (data terakhir yang masuk) "
                               "lalu upload Rec 01 terbaru, atau pilih rentang yang berisi data.")
        return res
    if "hookload" not in df or df["hookload"].notna().sum() < 20:
        res["warnings"].append("Hookload kosong: trip performance tidak bisa dihitung.")
        return res
    res["rot"] = rot_points(df, p)
    seg, meta = segments(df, p)
    res.update(meta)
    step = meta.get("step_s")
    if step and step > p["max_step_s"]:
        res["warnings"].append(f"Resolusi data ±{step:.0f} detik/sampel: terlalu kasar untuk waktu slips "
                               f"(satu sambungan ±1–3 menit). Perlu data ≤ {p['warn_step_s']:.0f} detik.")
        return res
    if step and step > p["warn_step_s"]:
        res["warnings"].append(f"Resolusi data ±{step:.0f} detik/sampel: waktu slips berketelitian ±{step:.0f} detik.")
    if seg.empty:
        res["warnings"].append("Tidak ada periode bit jauh di atas dasar (trip) di rentang ini.")
        return res
    st = stands(seg, p)
    if unit == "stand" and not seg.empty:
        one = seg[~seg["ins"] & seg["off"]]
        one = one[one["dbit"].abs().between(*UNITS["joint"].values())]
        singles = len(one)
        # trip dangkal (casing 18-5/8" BDSI 61 18 Des: 4 joint saat upload) cukup syarat stand dangkal, sama seperti trip_groups
        shallow = singles > 0 and float(one[["bit0", "bit1"]].max(axis=1).max()) <= p.get("shallow_ft", 0)
        need = p.get("trip_min_stands_shallow", p["trip_min_stands"]) if shallow else p["trip_min_stands"]
        if singles >= need and singles > 0.3 * max(len(st), 1):
            res["n_singles"] = singles
            res["warnings"].append(f"Terdeteksi {singles} tarikan ±20–44 ft (single joint, mis. lay down / pick up DP) yang tidak "
                                   "dihitung sebagai stand. Pilih String: Joint (single) untuk menghitung trip tersebut.")
    if st.empty:
        res["warnings"].append("Tidak ada stand terdeteksi (tidak ada trip di rentang ini).")
        return res
    st = st.sort_values("t").reset_index(drop=True)
    bm = {}
    if target_mode == "rig" and bench is not None:
        bm = bench(unit) or {}
        res["bench"] = bm.get("info")
    st["trip"] = trip_groups(st, p)
    # ringkasan hanya dari stand yang termasuk trip (stand lepas, mis. saat reaming/kerja pipa, tidak dihitung)
    sti = add_cycles(st[st["trip"] >= 0], p, shoe_md)
    tr = trips(sti, p)
    for d in ("TIH", "TOH"):
        s = sti[sti["dir"] == d]
        if len(s):
            trs = [t for t in tr if t["dir"] == d]
            res["summary"][d] = {**_stats(s["in_s"], s["out_s"]), "stands": int(len(s)), "trips": len(trs),
                                 "stands_per_h_med": round(float(np.median([t["stands_per_h"] for t in trs])), 1),
                                 "ft_per_h_med": round(float(np.median([t["ft_per_h"] for t in trs])))}
            res["kpi"][d] = {}
            sel, src = _select_targets(tg[unit], bm.get(d) or {}, target_mode)
            for loc in ("cased", "open", "all"):
                ss = s if loc == "all" else s[s["loc"] == loc]
                if len(ss) == 0:
                    continue
                tgt = all_target(res["kpi"][d], sel) if loc == "all" else sel[loc]
                res["kpi"][d][loc] = kpi(ss, tgt, tg.get("gross_ft_h"), p, src)
                if src == "rig" and loc != "all" and (bm.get(d) or {}).get(loc):
                    res["kpi"][d][loc]["bench"] = bm[d][loc]
                if loc == "all":   # target per lokasi untuk garis grafik "Semua" (cased di atas shoe, open di bawah)
                    res["kpi"][d][loc]["target_by_loc"] = {lc: res["kpi"][d][lc]["target"] for lc in ("cased", "open") if lc in res["kpi"][d]}
    sti = hook_excess(sti, p)
    res["trips"] = tr
    res["hook_top"] = hook_top(sti)
    res["by_depth"] = by_depth(sti, p, shoe_md)
    show = sti.tail(max_stands)
    nn = lambda v, k=2: None if v is None or pd.isna(v) else round(float(v), k)
    res["stands"] = [{"t": r.t.isoformat(), "dir": r.dir, "md": round(r.md), "ft": r.ft, "trip": int(r.trip),
                      "in_min": nn(r.in_s / 60 if r.in_s is not None and not pd.isna(r.in_s) else None),
                      "out_min": round(r.out_s / 60, 2), "cycle_min": nn(r.cycle_s / 60), "jph": nn(r.jph, 1),
                      "jph_roll": nn(r.jph_roll, 1), "crew": r.crew, "loc": r.loc, "hk": r.hk,
                      "hk_mv": nn(r.hk_mv, 1), "hk_ext": nn(r.hk_ext, 1), "hk_base": nn(r.hk_base, 1), "hk_xs": nn(r.hk_xs, 1),
                      "pumping": r.pumping, "pieces": int(getattr(r, "pieces", 1) or 1)} for r in show.itertuples()]
    res["n_stands_total"] = int(len(sti))
    return res
