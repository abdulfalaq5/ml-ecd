"""Ramalan ECD ke depan berbasis rencana operasi (ECD roadmap) + uji coba what-if.

Klien (24 Nov 2026): hampir semua run PHR sudah punya ECD terukur; yang dibutuhkan adalah ramalan beberapa jam
ke depan (6–12 jam) untuk siaga, dan bisa mengubah flow / RPM / WOB / MW untuk melihat responsnya.

Kenapa berbasis rencana: ramalan dari tren data saja lebih buruk daripada "ECD tetap" (uji BDSI 61), karena ECD
ke depan ditentukan keputusan yang belum terjadi. Jadi rencana operasi adalah input, seperti roadmap T&D.

Cara hitung tiap titik waktu (30 dtk) sepanjang rencana:
  1. ECD acuan = model ECD ⓥ pada kedalaman/TVD/MW rencana, dengan parameter ACUAN (kondisi 1 jam terakhir)
     + koreksi bias dari ECD terukur 1 jam terakhir (nilai beku setelah pompa mati tidak dipakai).
  2. Rugi gesek acuan APL = ECD acuan − MW.
  3. Respons parameter (fisika, sementara sampai PV/YP + hole size tersedia):
       flow : APL × (Q/Q_acuan)^n            n default 0,6 (aliran laminar annulus, power-law)
       RPM  : APL × (1 + k·ΔRPM/100)          k default 0,05 (rotasi menaikkan rugi gesek; kecil)
       WOB  : ROP = ROP_acuan × (WOB/WOB_acuan) → beban cutting annulus (konsentrasi cutting × (ρ_cutting − MW)),
              hanya bila ROP tidak dipaksa oleh target kedalaman + jam
     Model ML saja tidak dipakai untuk respons ini: uji BDSI 61 flow +10% → ECD ⓥ turun (arah salah), ROP tanpa efek.
  4. Pompa mati (sambung pipa): ECD = ESD ≈ MW (tidak ada rugi gesek). Sambungan disisipkan tiap `every_ft`
     selama `off_min` (default dari data sumur: BDSI 61 / ACS26 / BDSI 18 ≈ 62 ft, 5–6 menit).
  5. Margin terhadap PPFG approved di kedalaman rencana: sirkulasi vs FG & max(PP,SFG); pompa mati vs max(PP,SFG).

Lonjakan saat pompa hidup (surge) belum dimodelkan: ECD terukur masih beku ±5–7 menit setelah pompa hidup.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from ..config import get_settings
from . import hydraulics as hy
from .features import FEATURES, stale_ecd_mask
from .data import interp
from .margins import add_margins, ecd_at_depth

CUTTINGS_PPG = 21.7            # 2,6 SG
DEFAULT_CFG = {
    "step_s": 30, "calib_min": 60,
    "flow_exp": 0.6, "rpm_k": 0.05, "wob_rop_exp": 1.0,
    "hole_size": 8.5, "transport": 0.6, "cut_tau_min": 30.0, "cut_hole_size": 8.5,
    "every_ft": 62.0, "off_min": 5.5,
    # hidraulika annulus (core/hydraulics.py): respons flow = APL(Q)/APL(Q acuan) pada geometri yang sama
    # "auto" = aktif hanya bila PV & YP diisi. Uji mundur 5 sumur (24 Nov) dengan PV/YP contoh + lubang 8,5" untuk
    # semua section: MAE median 12 jam 0,141 (respons sementara) vs 0,156 (hidraulika) → tanpa data klien tidak dipakai.
    "hydraulics": "auto", "pv": None, "yp": None, "casing_id": None, "preset": None,
    "base": "hyd",       # dasar rugi gesek vs kedalaman/MW: "hyd" = hidraulika × kalibrasi; "ml" = ECD ⓥ + koreksi
    # muatan cutting acuan (klien 24 Des, BEKA 0259 07:27): "mean" = rata-rata ROP selama pompa hidup di jendela kalibrasi
    # (menit tanpa bor = 0); ROP bor acuan hanya dari ≥ 10 sampel bor dengan flow ≥ 80% flow acuan. Uji mundur 25 Des,
    # 30 sumur di luar data latih v10, step 2 jam, horizon 4 jam: rencana per jam MAE 0,157 → 0,133 (2–4 jam 0,171 →
    # 0,143; 21 sumur lebih baik, 1 lebih buruk: BNKO 565), parameter ditahan 0,125 → 0,124. "orig" = cara lama.
    "ref_rop_mode": "mean", "ref_rop_min_n": 10,
}
DEFAULT_TH = {"advisory_margin": 0.5, "warning_margin": 0.25, "critical_margin": 0.0}
CTRL = ("flow", "rpm", "wob", "rop", "mw")
Predictor = Callable[[pd.DataFrame], np.ndarray]


def predictor_from_artifact(art: dict | None) -> Predictor | None:
    if not art:
        return None
    feats = art["features"]
    return lambda X: art["model"].predict(X[feats])


# ------------------------------------------------------------------ acuan dari data sebelum T

@dataclass
class Reference:
    t0: pd.Timestamp
    bit_md: float
    hole_md: float
    mw: float
    flow: float
    rpm: float
    wob: float
    rop: float
    apl: float                       # ECD − MW terukur (median), atau dari model bila tak ada ECD
    bias: float                      # ECD terukur − ECD ⓥ (median)
    n_calib: int                     # jumlah titik ECD terukur untuk koreksi
    rop_cut: float = float("nan")    # ROP setara muatan cutting di annulus saat kalibrasi (nan = pakai rop)
    x: dict = field(default_factory=dict)     # nilai fitur acuan (median jendela)
    notes: list = field(default_factory=list)

    def public(self) -> dict:
        d = asdict(self)
        d.pop("x")
        d["t0"] = self.t0.isoformat()
        return {k: ((None if np.isnan(v) else round(v, 3)) if isinstance(v, float) else v) for k, v in d.items()}


def _med(s: pd.Series, default: float = np.nan) -> float:
    s = s.dropna()
    return float(s.median()) if len(s) else default


def reference(hist: pd.DataFrame, predict: Predictor | None, cfg: dict | None = None) -> Reference:
    """Kondisi acuan dari jendela `calib_min` terakhir saat pompa hidup (sebelum jam potong T)."""
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    if hist.empty:
        raise ValueError("tidak ada data sebelum jam mulai ramalan")
    fmin = get_settings().flow_min_gpm
    t0 = hist.index[-1]
    pumping = hist[hist["flow_in"] > fmin]
    notes = []
    win = pumping[pumping.index >= t0 - pd.Timedelta(minutes=cfg["calib_min"])]
    if len(win) < 10:
        win = pumping[pumping.index >= t0 - pd.Timedelta(hours=12)]
        notes.append("pompa hidup < 10 titik dalam jendela kalibrasi; acuan diambil dari 12 jam terakhir")
    if win.empty:
        raise ValueError("tidak ada data pompa hidup dalam 12 jam sebelum jam mulai; acuan flow tidak bisa ditentukan")
    hcol = "hole_reached" if "hole_reached" in hist else "hole_depth" if "hole_depth" in hist else "bit_depth"
    hole = hist[hcol].dropna()                  # hole_reached: tahan glitch (mis. spike 9.909 ft GW339)
    is_drill = (win.get("rop", 0) > 0) & (win["state"].isin(["DRILL_ROT", "SLIDE"]) if "state" in win else True)
    drill = win[is_drill]
    mean_mode = cfg.get("ref_rop_mode", "mean") == "mean"
    full = win["flow_in"] >= 0.8 * _med(win["flow_in"])
    if mean_mode:
        # dulu satu sampel 30 dtk saat pompa baru naik (BEKA 0259 24 Des 07:13: flow 265 dari 703 gpm, ROP 432, WOB 64,
        # sesudah hole depth melompat 1.828 → 1.896 ft) menjadi ROP acuan → cutting acuan semu, ramalan turun 0,44 ppg
        drill = win[is_drill & full]
        if len(drill) < cfg.get("ref_rop_min_n", 10):
            drill = win.iloc[0:0]
    mw = _med(hist["mw"].tail(20))
    if np.isnan(mw):
        raise ValueError("MW (Rec 04) kosong; ramalan butuh MW")
    x = {f: _med(win[f]) if f in win else np.nan for f in FEATURES}
    ref = Reference(
        t0=t0, bit_md=float(hist["bit_depth"].dropna().iloc[-1]),
        hole_md=float(hole.iloc[-1] if hcol == "hole_reached" else hole.max()) if len(hole) else np.nan,
        mw=mw, flow=_med(win["flow_in"]), rpm=_med(win.get("rpm", pd.Series(dtype=float)), 0.0),
        wob=_med(drill.get("wob", pd.Series(dtype=float)), _med(win.get("wob", pd.Series(dtype=float)), 0.0)),
        rop=_med(drill.get("rop", pd.Series(dtype=float)), 0.0), apl=np.nan, bias=0.0, n_calib=0, x=x, notes=notes)
    if mean_mode:
        # cutting di annulus saat PWD dikalibrasi ≈ rata-rata pembentukannya: ROP selama pompa hidup penuh, menit tanpa bor = 0
        r = win["rop"].where(is_drill & full, 0.0).fillna(0.0) if "rop" in win else pd.Series(0.0, index=win.index)
        ref.rop_cut = float(r[full].mean()) if full.any() else 0.0
    # koreksi dari ECD terukur (bukan nilai beku)
    e = win["ecd"].where(win["ecd"].between(7, 20)) if "ecd" in win else pd.Series(np.nan, index=win.index)
    stale = win["ecd_stale"] if "ecd_stale" in win else stale_ecd_mask(hist).reindex(win.index)
    ok = e.notna() & ~stale.fillna(False).astype(bool) & win["mw"].notna()
    if ok.sum() >= 5:
        ref.apl = _med(e[ok] - win.loc[ok, "mw"])
        ref.n_calib = int(ok.sum())
        if predict is not None:
            X = win.loc[ok, FEATURES].fillna(pd.Series(x))
            ref.bias = float(np.median(e[ok].to_numpy() - predict(X)))
    else:
        notes.append("tidak ada ECD terukur di jendela kalibrasi: tanpa koreksi bias (pakai ECD ⓥ apa adanya)")
        if predict is not None:
            X = win[FEATURES].fillna(pd.Series(x))
            ref.apl = _med(pd.Series(predict(X), index=win.index) - win["mw"])
    if np.isnan(ref.apl):
        raise ValueError("tidak ada ECD terukur maupun model ECD ⓥ untuk menentukan rugi gesek acuan")
    if ref.rop <= 0:
        notes.append("tidak ada data pengeboran di jendela acuan: ROP acuan 0 (segmen bor wajib isi ROP atau target + jam)")
    return ref


def connection_stats(frame: pd.DataFrame, min_n: int = 5) -> dict | None:
    """Jarak antar sambungan (ft) dan lama pompa mati (menit) dari data sumur. None bila kurang dari `min_n`."""
    if frame.empty or "hole_depth" not in frame:
        return None
    step = frame.index.to_series().diff().dt.total_seconds().median() or 30
    step = 30.0 if not np.isfinite(step) or step <= 0 else float(step)
    off = ((frame["flow_in"] < get_settings().flow_min_gpm) & ((frame["hole_depth"] - frame["bit_depth"]) < 60)).fillna(False)
    grp = (off != off.shift()).cumsum()
    seg = frame[off].groupby(grp[off])
    d = pd.DataFrame({"dur": seg.size() * step / 60, "hd": seg["hole_depth"].first()})
    d = d[(d["dur"] >= 1) & (d["dur"] <= 30)].sort_values("hd")
    gap = d["hd"].diff()
    gap = gap[(gap > 10) & (gap < 200)]
    if len(d) < min_n or len(gap) < min_n:
        return None
    return {"every_ft": round(float(gap.median()), 1), "off_min": round(float(d["dur"].median()), 1), "n": int(len(d))}


# ------------------------------------------------------------------ rencana → garis waktu

def _cuttings_ppg(rop: np.ndarray, flow: np.ndarray, hole_in: float, mw: np.ndarray, transport: float) -> np.ndarray:
    """Tambahan densitas annulus dari cutting (tanpa slip, dibagi rasio transport)."""
    area_ft2 = np.pi / 4 * (hole_in / 12) ** 2
    qc = np.asarray(rop, float) / 60 * area_ft2 * 7.48            # gpm volume cutting
    q = np.asarray(flow, float)
    ca = np.where(q > 0, qc / np.maximum(qc + q, 1e-9), 0.0) / transport
    return np.clip(ca, 0, 0.2) * (CUTTINGS_PPG - np.asarray(mw, float))


def _segment_rop(seg: dict, ref: Reference, start_md: float, cfg: dict, conn: bool, since_conn: float = 0.0) -> float:
    if seg.get("rop") is not None:
        return float(seg["rop"])
    to_md, hours = seg.get("to_md"), seg.get("hours")
    if to_md is not None and hours:
        dist = float(to_md) - start_md
        # sambungan yang jatuh sebelum target (terhitung dari sambungan terakhir; tidak ada sambungan di target)
        n_conn = max(int(np.ceil((since_conn + dist) / cfg["every_ft"] - 1e-9)) - 1, 0) if conn else 0
        on_bottom = hours * 60 - n_conn * cfg["off_min"]
        if on_bottom <= 0:
            raise ValueError(f"target {to_md} ft dalam {hours} jam tidak mungkin: waktu habis untuk sambung pipa")
        return dist / on_bottom * 60
    if seg.get("wob") is not None and ref.wob > 0 and ref.rop > 0:
        return ref.rop * (float(seg["wob"]) / ref.wob) ** cfg["wob_rop_exp"]
    if ref.rop > 0:
        return ref.rop
    raise ValueError("segmen bor butuh ROP, atau target kedalaman + jam (tidak ada ROP acuan)")


def build_timeline(ref: Reference, plan: list[dict], cfg: dict, connections: bool) -> tuple[pd.DataFrame, list]:
    """Segmen: {op: drill|circ|static, hours?, to_md?, flow?, rpm?, wob?, rop?, mw?}. Nilai kosong = nilai sebelumnya
    (awal: acuan). drill tanpa `hours` berhenti saat `to_md` tercapai."""
    step = cfg["step_s"]
    warns: list = []
    rows = []
    t = ref.t0
    hole = ref.hole_md if not np.isnan(ref.hole_md) else ref.bit_md
    bit = min(ref.bit_md, hole) if not np.isnan(ref.bit_md) else hole     # bit tak mungkin di bawah dasar lubang
    cur = {"flow": ref.flow, "rpm": ref.rpm, "wob": ref.wob, "rop": ref.rop, "mw": ref.mw}
    t_on = ref.x.get("t_pumps_on")
    t_on = 0.0 if t_on is None or np.isnan(t_on) else float(t_on)
    since_conn = 0.0
    off_left = 0.0
    for i, seg in enumerate(plan):
        op = seg.get("op", "drill")
        if op not in ("drill", "circ", "static"):
            raise ValueError(f"segmen {i + 1}: op harus drill / circ / static")
        for k in ("flow", "rpm", "wob", "mw"):
            if seg.get(k) is not None:
                cur[k] = float(seg[k])
        hours, to_md = seg.get("hours"), seg.get("to_md")
        seg_start = hole
        if op == "drill":
            if to_md is None and not hours:
                raise ValueError(f"segmen {i + 1}: bor butuh to_md dan/atau hours")
            if to_md is not None and float(to_md) <= hole:
                raise ValueError(f"segmen {i + 1}: to_md {to_md} ≤ kedalaman lubang {hole:.0f} ft")
            if bit < hole - 1:
                warns.append(f"segmen {i + 1}: bit {bit:.0f} ft di atas dasar {hole:.0f} ft; dianggap langsung ke dasar")
                bit = hole
            rop = _segment_rop(seg, ref, hole, cfg, connections, since_conn)
        elif not hours:
            raise ValueError(f"segmen {i + 1}: {op} butuh hours")
        else:
            rop = 0.0
        end_t = t + pd.Timedelta(hours=float(hours)) if hours else None
        guard = 0
        while True:
            if end_t is not None and t >= end_t:
                break
            if end_t is None and hole >= float(to_md) and off_left <= 0:
                break
            guard += 1
            if guard > 200_000:
                raise ValueError("rencana terlalu panjang")
            t = t + pd.Timedelta(seconds=step)
            pumps = op != "static" and off_left <= 0
            r_now = 0.0
            if off_left > 0:
                off_left -= step / 60
            elif op == "drill" and (to_md is None or hole < float(to_md)):
                r_now = rop
                adv = rop * step / 3600
                if to_md is not None:
                    adv = min(adv, float(to_md) - hole)
                hole += adv
                bit = hole
                since_conn += adv
                if connections and since_conn >= cfg["every_ft"] and (to_md is None or hole < float(to_md)):
                    since_conn = 0.0
                    off_left = cfg["off_min"]
            t_on = t_on + step / 60 if pumps else 0.0
            # bor dengan target + jam: setelah target tercapai pompa tetap jalan tanpa ROP/WOB = sirkulasi (klien 17 Des)
            lab = "circ" if op == "drill" and r_now == 0 and to_md is not None and hole >= float(to_md) - 1e-6 else op
            rows.append({"time": t, "seg": i + 1, "op": lab if pumps or op == "static" else "sambung",
                         "pumps": pumps, "bit_depth": bit, "hole_depth": hole,
                         "flow": cur["flow"] if pumps else 0.0, "rpm": cur["rpm"] if pumps else 0.0,
                         "wob": cur["wob"] if r_now > 0 else 0.0, "rop": r_now, "mw": cur["mw"], "t_on": t_on})
        if op == "drill" and to_md is not None and hole < float(to_md) - max(5.0, 0.02 * (float(to_md) - seg_start)):
            warns.append(f"segmen {i + 1}: target {to_md} ft tidak tercapai dalam {hours} jam (berhenti di {hole:.0f} ft)")
    if not rows:
        raise ValueError("rencana kosong")
    return pd.DataFrame(rows).set_index("time"), warns


def _tvd_inc(md: np.ndarray, survey: pd.DataFrame | None, ref: Reference) -> tuple[np.ndarray, np.ndarray]:
    if survey is None or survey.empty or survey["tvd"].notna().sum() < 2:
        tvd0, inc0 = ref.x.get("tvd_bit"), ref.x.get("inc_bit")
        tvd0 = ref.bit_md if tvd0 is None or np.isnan(tvd0) else tvd0
        inc0 = 0.0 if inc0 is None or np.isnan(inc0) else inc0
        return tvd0 + (md - ref.bit_md) * np.cos(np.radians(inc0)), np.full(len(md), inc0)
    sv = survey.dropna(subset=["md", "tvd"]).sort_values("md")
    tvd = np.interp(md, sv["md"], sv["tvd"])
    inc_s = sv["inc"].ffill().fillna(0)
    inc = np.interp(md, sv["md"], inc_s)
    beyond = md > sv["md"].iloc[-1]
    tvd[beyond] = sv["tvd"].iloc[-1] + (md[beyond] - sv["md"].iloc[-1]) * np.cos(np.radians(inc_s.iloc[-1]))
    return tvd, inc


def evaluate(tl: pd.DataFrame, ref: Reference, predict: Predictor | None, survey: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    out = tl.copy()
    md = out["bit_depth"].to_numpy(float)
    tvd, inc = _tvd_inc(md, survey, ref)
    if predict is not None:
        X = pd.DataFrame({f: ref.x.get(f, np.nan) for f in FEATURES}, index=out.index)
        X["bit_depth"], X["tvd_bit"], X["inc_bit"] = md, tvd, inc
        X["off_bottom"] = (out["hole_depth"] - out["bit_depth"]).clip(lower=0)
        X["mw"] = out["mw"]
        X["block_vel"] = out["rop"] / 60
        X["t_pumps_on"] = np.where(out["pumps"], out["t_on"].clip(upper=120), X["t_pumps_on"])
        X["flow_in"], X["rpm"] = ref.flow, ref.rpm
        X["wob"], X["rop"] = ref.wob, ref.rop
        X = X.fillna(pd.Series({f: v for f, v in ref.x.items() if v is not None and not np.isnan(v)}))
        ecd_ref = predict(X) + ref.bias
        apl_ref = np.clip(ecd_ref - out["mw"].to_numpy(), 0, None)
    else:
        apl_ref = np.full(len(out), ref.apl)
    out["tvd_bit"], out["inc_bit"] = tvd, inc
    q = out["flow"].where(out["pumps"], ref.flow).to_numpy(float)
    r = out["rpm"].where(out["pumps"], ref.rpm).to_numpy(float)
    f_flow = (np.maximum(q, 0) / max(ref.flow, 1.0)) ** cfg["flow_exp"]
    h = cfg.get("_hyd")
    if h:
        args = (h["rheo"], h["hole_size"], h["casing_id"], h["shoe_md"], h["string"])
        mwv = out["mw"].to_numpy(float)
        p = hy.ecd_add(q, md, tvd, mwv, *args)
        p0 = hy.ecd_add(ref.flow, md, tvd, mwv, *args)
        f_flow = np.where(p0 > 1e-6, p / np.where(p0 > 1e-6, p0, 1.0), f_flow)
        out["apl_hyd"] = p
        if h["base"] == "hyd":
            apl_ref = h["c"] * p0
    f_rpm = np.clip(1 + cfg["rpm_k"] * (r - ref.rpm) / 100, 0.8, None)
    # respons cutting memakai lubang kalibrasi (cut_hole_size), bukan lubang asli: uji mundur 5 sumur (24 Nov) — dengan
    # lubang 12-1/4" asli lonjakan ECD dari perubahan ROP 2× terlalu besar (MAE 0,167 → 0,253 ppg)
    ch = cfg.get("cut_hole_size") or cfg["hole_size"]
    cut = _cuttings_ppg(out["rop"], q, ch, out["mw"], cfg["transport"]) \
        - _cuttings_ppg(np.full(len(out), ref.rop_cut if np.isfinite(ref.rop_cut) else ref.rop), np.full(len(out), ref.flow), ch, out["mw"], cfg["transport"])
    a = min(1.0, cfg["step_s"] / 60 / cfg["cut_tau_min"])
    lag = np.zeros(len(cut))
    for i in range(len(cut)):                 # cutting menumpuk / terangkat bertahap (≈ waktu bottoms-up)
        prev = lag[i - 1] if i else 0.0
        lag[i] = prev + (cut[i] - prev) * a if out["pumps"].iat[i] else prev
    out["apl_ref"] = apl_ref
    out["d_flow"] = apl_ref * (f_flow - 1)
    out["d_rpm"] = apl_ref * f_flow * (f_rpm - 1)
    out["d_cut"] = lag
    out["ecd_circ_all"] = out["mw"] + apl_ref * f_flow * f_rpm + lag        # seandainya sirkulasi
    out["ecd_circ"] = out["ecd_circ_all"].where(out["pumps"])
    out["esd"] = out["mw"]
    out["ecd"] = np.where(out["pumps"], out["ecd_circ"], out["esd"])
    return out


def _margins(tl: pd.DataFrame, ppfg: pd.DataFrame | None, shoe_md: float | None, th: dict) -> pd.DataFrame:
    out = tl
    if ppfg is None or ppfg.empty:
        out["margin"] = np.nan
        out["margin_kind"] = None
        out["level"] = "TANPA PPFG"
        return out
    m = add_margins(out, ppfg, shoe_md, ecd_col="ecd")
    # bit masih di dalam casing: formasi di kedalaman bit tertutup casing, jadi batas di bit tidak berlaku. Yang terbuka hanya
    # open hole di bawah shoe: FG terlemah di atas, dan lumpur statis (tidak bersirkulasi di bawah bit) terhadap batas bawahnya.
    # shoe lebih dalam dari lubang = shoe section berikutnya (hitung mundur): casing itu belum ada, jangan sembunyikan batas di bit.
    cased = ((out["bit_depth"] < shoe_md - 1) & (out["hole_depth"] > shoe_md)) if shoe_md is not None else pd.Series(False, index=out.index)
    static = out["esd"] - m["lower_md"].fillna(m["lower_bit"])          # klien 25 Des: batas bawah di MD sekarang
    for c in ("fg_bit", "lower_bit", "margin_up_bit"):
        m[c] = m[c].where(~cased)
    m["in_casing"] = cased
    up = m[["margin_up_bit", "margin_up_oh"]].min(axis=1, skipna=True)
    low = m["margin_low"].where(~cased, static)
    circ = pd.concat([up, low], axis=1).min(axis=1, skipna=True)
    out = m
    out["margin"] = np.where(out["pumps"], circ, static)
    out["margin_fg"], out["margin_pp"] = up, low      # panel margin di grafik Ramalan
    # batas bawah = max(PP, SFG): sebut yang menentukan (klien 9 Des: SFG 10,7 di SIKL 038 tertulis "PP (kick)")
    sfg_low = m["lower_bit"] > interp(m["bit_depth"], ppfg["md"], ppfg["pp"]) + 1e-6 if "pp" in ppfg else pd.Series(False, index=m.index)
    low_kind = np.where(cased, "statis vs PP/SFG", np.where(sfg_low, "SFG (collapse)", "PP (kick)"))
    # FG yang menentukan: di bit, atau titik terlemah open hole (klien 28 Des) → jenis + kedalaman titiknya sendiri
    oh_wins = (m["margin_up_oh"] < m["margin_up_bit"]) | (m["margin_up_bit"].isna() & m["margin_up_oh"].notna())
    fg_kind = np.where(oh_wins, "FG open hole (loss)", "FG (loss)")
    out["margin_kind"] = np.where(out["pumps"], np.where(up <= low, fg_kind, low_kind), "statis vs PP/SFG")
    out["margin_md"] = np.where(out["pumps"] & (up <= low) & oh_wins, m["fg_oh_md"], np.nan)
    lvl = pd.Series("NORMAL", index=out.index, dtype=object)
    lvl[out["margin"] <= th["advisory_margin"]] = "ADVISORY"
    lvl[out["margin"] <= th["warning_margin"]] = "WARNING"
    lvl[out["margin"] <= th["critical_margin"]] = "CRITICAL"
    lvl[out["margin"].isna()] = "TANPA PPFG"
    out["level"] = lvl
    return out


def _summary(tl: pd.DataFrame, ref: Reference) -> dict:
    def at(i):
        return {"time": i.isoformat(), "md": round(float(tl.at[i, "bit_depth"]), 0)}
    circ = tl["ecd_circ"].dropna()
    s = {"start": ref.t0.isoformat(), "end": tl.index[-1].isoformat(), "hours": round((tl.index[-1] - ref.t0).total_seconds() / 3600, 2),
         "md_start": round(ref.hole_md, 0), "md_end": round(float(tl["hole_depth"].iloc[-1]), 0),
         "connections": int(((tl["op"] == "sambung") & (tl["op"].shift() != "sambung")).sum()),
         "ecd_circ_max": None, "esd_min": round(float(tl["esd"].min()), 2), "margin_min": None, "first": {}, "td": None}
    # waktu mencapai kedalaman akhir (TD rencana), terpisah dari akhir rencana bila sesudahnya masih sirkulasi / diam
    hd = tl["hole_depth"]
    if float(hd.iloc[-1]) > ref.hole_md + 1:
        dr = tl.index[tl["rop"] > 0]
        i = dr[-1] if len(dr) else hd.index[hd >= float(hd.iloc[-1]) - 0.01][0]     # langkah bor terakhir = tiba di TD
        s["td"] = {"time": i.isoformat(), "md": round(float(hd.iloc[-1]), 0), "hours": round((i - ref.t0).total_seconds() / 3600, 2)}
    if len(circ):
        i = circ.idxmax()
        s["ecd_circ_max"] = {"ecd": round(float(circ.max()), 2), **at(i)}
    if tl["margin"].notna().any():
        i = tl["margin"].idxmin()
        s["margin_min"] = {"margin": round(float(tl.at[i, "margin"]), 2), "kind": tl.at[i, "margin_kind"], **at(i)}
        mmd = tl.at[i, "margin_md"] if "margin_md" in tl else np.nan
        if pd.notna(mmd):                       # titik terlemah open hole: kedalaman titik itu, bit di "md"
            s["margin_min"]["at_md"] = round(float(mmd), 0)
        for lv in ("ADVISORY", "WARNING", "CRITICAL"):
            hit = tl.index[tl["level"].isin({"ADVISORY": ["ADVISORY", "WARNING", "CRITICAL"], "WARNING": ["WARNING", "CRITICAL"],
                                              "CRITICAL": ["CRITICAL"]}[lv])]
            if len(hit):
                s["first"][lv] = {**at(hit[0]), "kind": tl.at[hit[0], "margin_kind"], "margin": round(float(tl.at[hit[0], "margin"]), 2)}
    return s


# P10/P90 selisih (ECD terukur − ramalan) per jam ke depan, ppg. Uji mundur 25 Des 2026 sesudah muatan cutting acuan
# rata-rata waktu (ref_rop_mode "mean"): 1.222 jam mulai di 30 sumur yang TIDAK melatih model v10, tiap 2 jam, horizon
# 4 jam, skenario rencana per jam dari data aktual; bobot sama per sumur. Median selisih ±0,02 (dulu ramalan cenderung
# terlalu rendah: pita 22 Des −0,18/+0,33 di 2 jam). Cakupan saat satu sumur ditahan: rata-rata 80% (target 80%;
# terendah BNKO 565 38%, BLSO-717 52%). Titik 9 jam = titik 3,75 jam × rasio pelebaran 4,5 → 9 jam uji 12 Des
# (P10 ×1,12, P90 ×1,18): belum diuji langsung. Rencana di uji = rencana kasar dari data asli: pita tidak mencakup
# perubahan rencana (MW naik, dll).
BAND_H = (0.15, 0.5, 1.0, 1.5, 2.0, 3.0, 3.75, 9.0)
BAND_P10 = (-0.17, -0.17, -0.18, -0.20, -0.21, -0.22, -0.22, -0.24)
BAND_P90 = (0.14, 0.14, 0.17, 0.19, 0.20, 0.22, 0.23, 0.27)
BAND_INFO = {"cuts": 1222, "wells": 30, "coverage": 80, "max_h": 12, "measured_h": 4}
PSI = 0.052


def band_offsets(h) -> tuple[np.ndarray, np.ndarray]:
    """Geseran P10 / P90 (ppg) terhadap ramalan pada `h` jam sesudah jam mulai."""
    h = np.asarray(h, dtype=float)
    return np.interp(h, BAND_H, BAND_P10), np.interp(h, BAND_H, BAND_P90)


def add_band(tl: pd.DataFrame, t0: pd.Timestamp) -> pd.DataFrame:
    """Rentang empiris P10–P90 ECD sirkulasi. Batas bawah tidak di bawah MW (rugi gesek ≥ 0)."""
    lo, hi = band_offsets((tl.index - t0).total_seconds().to_numpy(float) / 3600)
    e = tl["ecd_circ_all"]
    tl["ecd_p10"] = np.maximum(e + lo, np.minimum(tl["mw"], e))
    tl["ecd_p90"] = e + hi
    return tl


def window_table(tl: pd.DataFrame, ppfg: pd.DataFrame | None, shoe_md: float | None = None) -> dict:
    """Angka awal → akhir rencana (format klien 10 Des). Tekanan memakai TVD survey: psi = 0,052 × ppg × TVD(ft).
    ECD = sirkulasi. Margin atas = terkecil dari FG di bit dan FG minimum open hole; statis = MW − batas bawah tertinggi open hole."""
    def row(i):
        x = tl.iloc[i]
        g = lambda k: None if k not in tl or pd.isna(x[k]) else float(x[k])  # noqa: E731
        md, tvd, mw, ecd = g("bit_depth"), g("tvd_bit"), g("mw"), g("ecd_circ_all")
        cased = bool(x["in_casing"]) if "in_casing" in tl else False
        at = lambda c: None if cased or ppfg is None or ppfg.empty or c not in ppfg or ppfg[c].notna().sum() == 0 else float(interp(np.array([md]), ppfg["md"], ppfg[c])[0])  # noqa: E731
        pp, sfg = at("pp"), at("sfg")
        # klien 28 Des: FG di bit vs titik terlemah open hole, masing-masing terhadap ECD di kedalamannya sendiri
        fg_bit, fg_oh, k = g("fg_bit"), g("fg_oh"), g("oh_k")
        e_oh = lambda e: None if e is None or mw is None or k is None else mw + max(e - mw, 0.0) * k  # noqa: E731
        ecd_oh, p90_oh = e_oh(ecd), e_oh(g("ecd_p90"))
        d0 = lambda a, b: None if a is None or b is None else a - b  # noqa: E731
        m_bit, m_oh = d0(fg_bit, ecd), d0(fg_oh, ecd_oh)
        mins = lambda *v: min([a for a in v if a is not None], default=None)  # noqa: E731
        oh_gov = m_oh is not None and (m_bit is None or m_oh < m_bit)
        fg = fg_oh if oh_gov else (fg_bit if fg_bit is not None else fg_oh)
        low = g("lower_md") if g("lower_md") is not None else g("lower_bit")
        low_md = g("hole_depth") if cased and g("hole_depth") is not None else md
        d = lambda a, b: None if a is None or b is None else a - b  # noqa: E731
        o = {"md": md, "tvd": tvd, "mw": mw, "ecd": ecd, "ecd_p10": g("ecd_p10"), "ecd_p90": g("ecd_p90"), "apl": ecd - mw,
             "hydrostatic_psi": PSI * mw * tvd, "apl_psi": PSI * (ecd - mw) * tvd, "bhcp_psi": PSI * ecd * tvd,
             "gradient_psi_ft": PSI * ecd, "pp": pp, "sfg": sfg, "fg": fg, "lower_oh": low, "m_pp": d(ecd, pp), "m_sfg": d(ecd, sfg),
             "m_fg": mins(m_bit, m_oh), "m_fg_p90": mins(d(fg_bit, g("ecd_p90")), d(fg_oh, p90_oh)), "m_static": d(mw, low),
             "lower_oh_md": low_md, "fg_bit": fg_bit, "fg_oh": fg_oh, "fg_oh_md": g("fg_oh_md"), "ecd_oh": ecd_oh,
             "m_fg_bit": m_bit, "m_fg_oh": m_oh, "fg_at": "oh" if oh_gov else "bit"}
        nd = {"md": 0, "tvd": 0, "lower_oh_md": 0, "fg_oh_md": 0, "hydrostatic_psi": 0, "apl_psi": 0, "bhcp_psi": 0, "gradient_psi_ft": 3}
        return {k: v if isinstance(v, str) else None if v is None or pd.isna(v) else round(v, nd.get(k, 2)) for k, v in o.items()}
    last = bool(tl["in_casing"].iloc[-1]) if "in_casing" in tl else False
    return {"start": row(0), "end": row(-1), "band": BAND_INFO, "in_casing": last, "shoe_md": shoe_md}


def window_profile(ppfg: pd.DataFrame | None, shoe_md: float | None, tl: pd.DataFrame, n: int = 250) -> dict | None:
    """PP / SFG / FG per kedalaman untuk grafik mud weight window: dari shoe (atau 500 ft di atas bit awal) sampai sedikit di bawah akhir rencana."""
    if ppfg is None or ppfg.empty:
        return None
    end = float(tl["hole_depth"].max())
    bit0 = float(tl["bit_depth"].min())
    top = shoe_md if shoe_md is not None and shoe_md < end else max(bit0 - 500, 0)
    if shoe_md is None:
        top = min(top, bit0)
    x = np.unique(np.linspace(top, end + max(50, 0.05 * (end - top)), n).round(1))
    r = lambda v: [None if np.isnan(a) else round(float(a), 2) for a in v]  # noqa: E731
    cols = {c: interp(x, ppfg["md"], ppfg[c]) if c in ppfg else np.full(len(x), np.nan) for c in ("pp", "sfg", "fg_min")}
    return {"md": [float(a) for a in x], "shoe_md": shoe_md, "ppfg_max_md": float(ppfg["md"].max()), **{k: r(v) for k, v in cols.items()}}


def fg_ahead(ppfg: pd.DataFrame | None, bit_md: float | None, look_ft: float = 1000.0) -> dict | None:
    """Klien 25 Des ("bentar lagi menuju FG min 10,2 ppg"): FG min terkecil di bawah bit sampai `look_ft` ke depan, dengan
    kedalaman dan jaraknya dari bit. None bila tidak ada PPFG di depan bit."""
    if ppfg is None or ppfg.empty or bit_md is None or not np.isfinite(bit_md) or "fg_min" not in ppfg:
        return None
    seg = ppfg[(ppfg["md"] > bit_md) & (ppfg["md"] <= bit_md + look_ft)][["md", "fg_min"]].dropna()
    if seg.empty:
        return None
    i = seg["fg_min"].idxmin()
    fg_bit = float(interp(np.array([bit_md]), ppfg["md"], ppfg["fg_min"])[0])
    return {"fg": round(float(seg.at[i, "fg_min"]), 2), "md": round(float(seg.at[i, "md"]), 0), "dist": round(float(seg.at[i, "md"] - bit_md), 0),
            "fg_bit": None if np.isnan(fg_bit) else round(fg_bit, 2), "look_ft": look_ft}


def lookahead(tl: pd.DataFrame, ref: "Reference", margin: float = 0.25, bin_ft: float = 10.0) -> dict:
    """Klien 26 Des ("ECD forecast seperti RSS geosteering"): ramalan otomatis dari parameter saat ini (hold_plan, tanpa
    sambung pipa) diringkas per kedalaman bit untuk kartu mud weight window realtime, + kapan / di mana P90 pertama kali
    masuk FG − margin ("mendekati") dan ≥ FG ("menyentuh"). Bit tidak maju (sirkulasi) → satu titik di kedalaman bit."""
    t = tl[tl["pumps"].fillna(False).astype(bool)] if "pumps" in tl else tl
    t = t.dropna(subset=["bit_depth", "ecd_circ_all"])
    if t.empty:
        return {"empty": True}
    t0 = ref.t0
    hrs = (t.index - t0).total_seconds() / 3600.0
    t = t.assign(_h=hrs, _b=(t["bit_depth"] / bin_ft).round() * bin_ft)
    g = t.groupby("_b", sort=True)
    agg = pd.DataFrame({"ecd": g["ecd_circ_all"].median(), "p10": g["ecd_p10"].min(), "p90": g["ecd_p90"].max(),
                        "fg": g["fg_bit"].min() if "fg_bit" in t else np.nan, "low": g["lower_bit"].max() if "lower_bit" in t else np.nan,
                        "h": g["_h"].min()})
    rr = lambda v, nd=2: [None if pd.isna(x) else round(float(x), nd) for x in v]  # noqa: E731

    def first(cond: pd.Series, kind: str) -> dict | None:
        hit = t[cond.reindex(t.index).fillna(False).astype(bool)]
        if hit.empty:
            return None
        i = hit.index[0]
        return {"kind": kind, "md": round(float(hit.at[i, "bit_depth"])), "hours": round(float(hit.at[i, "_h"]), 2),
                "t": i.isoformat(), "dist_ft": round(float(hit.at[i, "bit_depth"] - t["bit_depth"].iloc[0])),
                "p90": round(float(hit.at[i, "ecd_p90"]), 2), "ecd": round(float(hit.at[i, "ecd_circ_all"]), 2),
                "fg": None if pd.isna(hit.at[i, "fg_bit"]) else round(float(hit.at[i, "fg_bit"]), 2)}
    fg = t["fg_bit"] if "fg_bit" in t else pd.Series(np.nan, index=t.index)
    low = t["lower_bit"] if "lower_bit" in t else pd.Series(np.nan, index=t.index)
    return {"empty": False, "t0": t0.isoformat(), "hours": round(float(hrs.max()), 2), "margin": margin,
            "rop": None if not np.isfinite(ref.rop_cut if np.isfinite(ref.rop_cut) else ref.rop) else round(float(ref.rop_cut if np.isfinite(ref.rop_cut) else ref.rop), 1),
            "flow": round(float(ref.flow), 0) if np.isfinite(ref.flow) else None, "rpm": round(float(ref.rpm), 0) if np.isfinite(ref.rpm) else None,
            "mw": round(float(ref.mw), 2) if np.isfinite(ref.mw) else None,
            "start_md": round(float(t["bit_depth"].iloc[0])), "end_md": round(float(t["bit_depth"].iloc[-1])),
            "md": [float(x) for x in agg.index], "ecd": rr(agg["ecd"]), "p10": rr(agg["p10"]), "p90": rr(agg["p90"]),
            "fg": rr(agg["fg"]), "low": rr(agg["low"]), "h": rr(agg["h"]),
            "near": first(t["ecd_p90"] >= fg - margin, "near"), "touch": first(t["ecd_p90"] >= fg, "touch"),
            "below": first(t["ecd_p10"] <= low, "below")}


def corridor_flow_min(hole_size: float | None, th: dict) -> tuple[float, float]:
    """Flow minimum koridor (bawah, atas) menurut ukuran lubang section aktif: klien 27 Des — 17-1/2" dan 12-1/4" 600 gpm,
    lubang kecil 400–450 gpm. Ukuran lubang tidak diketahui → aturan lubang kecil."""
    big = float(th.get("steer_big_hole_in", 12.0))
    if hole_size is not None and np.isfinite(float(hole_size)) and float(hole_size) >= big:
        q = float(th.get("steer_flow_min_big", 600.0))
        return q, q
    return float(th.get("steer_flow_min", 400.0)), float(th.get("steer_flow_min_hi", 450.0))


def corridor(run: Callable[[float, float], pd.DataFrame], ref: "Reference", margin: float = 0.15, flow_min: float = 400.0,
             flow_min_hi: float = 450.0, mw_step: float = 0.2, step_gpm: float = 25.0, hole_size: float | None = None) -> dict:
    """Klien 26 Des (koridor steering): flow maksimum supaya ECD P90 sepanjang ramalan tetap ≤ FG min − `margin`, untuk MW
    sekarang dan skenario sloughing MW + `mw_step`. `run(flow, mw)` = timeline ramalan dengan flow / MW itu (ROP ditahan).
    Flow yang dicoba: kelipatan `step_gpm` dari 300 gpm sampai ±15% di atas flow sekarang (min 700) + flow sekarang.
    Status per skenario: ok (flow maks ≥ batas atas flow minimum), sempit (flow maks di antara 300 dan batas atas flow
    minimum), habis (pada flow terendah pun P90 melewati batas)."""
    q_now = float(ref.flow) if np.isfinite(ref.flow) else np.nan
    mw_now = float(ref.mw) if np.isfinite(ref.mw) else np.nan
    if not np.isfinite(q_now) or not np.isfinite(mw_now) or q_now <= 0:
        return {"empty": True, "reason": "flow / MW acuan tidak ada (pompa mati)"}
    top = max(700.0, q_now * 1.15)
    grid = sorted({*np.arange(300.0, top + 1e-6, step_gpm).round(0).tolist(), round(q_now)})

    def check(tl: pd.DataFrame) -> dict | None:
        t = tl[tl["pumps"].fillna(False).astype(bool)] if "pumps" in tl else tl
        if "fg_bit" not in t:
            return None
        t = t.dropna(subset=["ecd_p90", "fg_bit"])
        if t.empty:
            return None
        slack = (t["fg_bit"] - margin) - t["ecd_p90"]
        fg, p90, at_md = t["fg_bit"], t["ecd_p90"], t["bit_depth"]
        if "fg_oh" in t and "oh_k" in t and t["fg_oh"].notna().any():
            # titik terlemah open hole terhadap P90 di kedalaman itu (klien 28 Des)
            p90_oh = pd.Series(ecd_at_depth(t["ecd_p90"], t["mw"], t["oh_k"].to_numpy(float)), index=t.index)
            s_oh = (t["fg_oh"] - margin) - p90_oh
            oh = s_oh < slack
            slack = slack.where(~oh, s_oh)
            fg, p90, at_md = fg.where(~oh, t["fg_oh"]), p90.where(~oh, p90_oh), at_md.where(~oh, t["fg_oh_md"])
        i = slack.idxmin()
        return {"ok": bool(slack.min() >= 0), "slack": round(float(slack.min()), 3), "md": round(float(at_md[i])),
                "fg": round(float(fg[i]), 2), "p90": round(float(p90[i]), 2)}

    scen = []
    for dmw in (0.0, mw_step):
        mw = round(mw_now + dmw, 2)
        res: dict = {}

        def at(q: float) -> dict | None:
            if q not in res:
                res[q] = check(run(q, mw))
            return res[q]
        lo_r, hi_r = at(grid[0]), at(grid[-1])
        at(round(q_now))
        if lo_r is None and hi_r is None:
            return {"empty": True, "reason": "tidak ada FG min di sepanjang ramalan (PPFG tidak menjangkau / bit di casing)"}
        # ECD naik dengan flow → cari flow terbesar yang lolos dengan bisection di atas grid
        good = lambda q: bool(at(q) and at(q)["ok"])  # noqa: E731
        if good(grid[-1]):
            qmax = grid[-1]
        elif not good(grid[0]):
            qmax = None
        else:
            a, b = 0, len(grid) - 1              # grid[a] lolos, grid[b] tidak
            while b - a > 1:
                c = (a + b) // 2
                a, b = (c, b) if good(grid[c]) else (a, c)
            qmax = grid[a]
        cur = res.get(round(q_now))
        lim = res[qmax] if qmax is not None else res[grid[0]]
        status = "habis" if qmax is None else ("sempit" if qmax < flow_min_hi else "ok")
        scen.append({"dmw": dmw, "mw": mw, "max_flow": qmax, "status": status, "capped": qmax is not None and qmax >= grid[-1],
                     "now_ok": bool(cur and cur["ok"]), "now_slack": cur["slack"] if cur else None,
                     "now_p90": cur["p90"] if cur else None, "limit_md": lim["md"] if lim else None,
                     "limit_fg": lim["fg"] if lim else None, "limit_p90": lim["p90"] if lim else None})
    return {"empty": False, "margin": margin, "flow_min": flow_min, "flow_min_hi": flow_min_hi, "mw_step": mw_step, "hole_size": hole_size,
            "flow_now": round(q_now), "mw_now": round(mw_now, 2), "grid": [grid[0], grid[-1], step_gpm], "scenarios": scen}


def ecdv_by_depth(h: pd.DataFrame, offset: float, top: float | None, col: str = "ecd_pred", bin_ft: float = 10.0,
                  hole_col: str = "hole_depth") -> dict | None:
    """ECD ⓥ per kedalaman sensor (median per `bin_ft`) sepanjang section, syarat sama dengan pwd_by_depth (pompa hidup,
    bit di dasar): pembanding PWD di grafik mud weight window realtime (klien 25 Des)."""
    if h is None or h.empty or not {col, "bit_depth", "flow_in"} <= set(h.columns):
        return None
    hole = h[hole_col] if hole_col in h else h["bit_depth"]
    ok = h[col].between(7, 20) & (h["flow_in"] > get_settings().flow_min_gpm) & ((hole - h["bit_depth"]) < 30)
    d = pd.DataFrame({"v": h[col][ok], "md": h["bit_depth"][ok] - offset}).dropna()
    if top is not None:
        d = d[d["md"] >= top]
    if d.empty:
        return None
    q = d.groupby((d["md"] // bin_ft) * bin_ft + bin_ft / 2)["v"].median()
    return {"md": [round(float(x), 1) for x in q.index], "med": [round(float(x), 3) for x in q], "bin_ft": bin_ft}


def pwd_by_depth(h: pd.DataFrame, offset: float, top: float | None, bin_ft: float = 10.0, hole_col: str = "hole_depth") -> dict | None:
    """Klien 20 Des (BEKA 0259): ECD terukur per kedalaman sensor (bit − offset) untuk grafik mud weight window, sepanjang
    section (sejak `top`) — bukan titik per 30 dtk yang menumpuk. Hanya saat pompa hidup, bit di dasar (< 30 ft), PWD tidak beku.
    Hasil: median + P10 / P90 per `bin_ft`, dan bacaan valid terakhir (ECD, kedalaman sensor, jam)."""
    need = {"ecd", "bit_depth", "flow_in"}
    if h is None or h.empty or not need <= set(h.columns):
        return None
    hole = h[hole_col] if hole_col in h else h["bit_depth"]
    stale = h["ecd_stale"].fillna(False).astype(bool) if "ecd_stale" in h else stale_ecd_mask(h).fillna(False).astype(bool)
    ok = h["ecd"].between(7, 20) & ~stale & (h["flow_in"] > get_settings().flow_min_gpm) & ((hole - h["bit_depth"]) < 30)
    d = pd.DataFrame({"ecd": h["ecd"][ok], "md": h["bit_depth"][ok] - offset}).dropna()
    if top is not None:
        d = d[d["md"] >= top]
    if d.empty:
        return None
    g = d.groupby((d["md"] // bin_ft) * bin_ft + bin_ft / 2)["ecd"]
    q = g.agg(med="median", p10=lambda x: x.quantile(0.1), p90=lambda x: x.quantile(0.9), n="size")
    r = lambda v: [round(float(x), 3) for x in v]  # noqa: E731
    last = d.index.max()
    return {"md": r(q.index), "med": r(q["med"]), "p10": r(q["p10"]), "p90": r(q["p90"]), "n": [int(x) for x in q["n"]],
            # sama dengan "ECD aktual terakhir" di ringkasan: median 10 menit terakhir
            "last": {"ecd": round(float(d["ecd"][d.index >= last - pd.Timedelta(minutes=10)].median()), 2), "md": round(float(d.loc[last, "md"]), 0),
                     "bit": round(float(d.loc[last, "md"] + offset), 0), "t": last.isoformat()},
            "offset": round(float(offset), 1), "bin_ft": bin_ft}


LEVELS = ("NORMAL", "ADVISORY", "WARNING", "CRITICAL")


def hourly_table(tl: pd.DataFrame) -> list[dict]:
    """Ringkasan per jam rencana untuk laporan: kedalaman, ECD sirkulasi maks, MW, margin terkecil, level tertinggi."""
    if not len(tl):
        return []
    r = lambda v, d=2: None if v is None or pd.isna(v) else round(float(v), d)  # noqa: E731
    hour = ((tl.index - tl.index[0]).total_seconds() // 3600).astype(int)
    rows = []
    for h, g in tl.groupby(hour):
        lv = [x for x in LEVELS if (g["level"] == x).any()]
        i = g["margin"].idxmin() if g["margin"].notna().any() else None
        rows.append({"jam_ke": int(h) + 1, "mulai": g.index[0].isoformat(), "md_akhir": r(g["hole_depth"].iloc[-1], 0),
                     "ecd_maks": r(g["ecd_circ"].max()), "mw": r(g["mw"].iloc[-1]), "fg_min_oh": r(g["fg_oh"].min()) if "fg_oh" in g else None,
                     "margin_min": r(g.at[i, "margin"]) if i is not None else None,
                     "margin_ke": g.at[i, "margin_kind"] if i is not None else None, "level": lv[-1] if lv else None})
    return rows


def regression(y: pd.Series, p: pd.Series, tol: float = 0.2, n_scatter: int = 800) -> dict | None:
    """Regresi ECD terukur terhadap ramalan (uji coba): R², r² korelasi, garis terukur = a·ramalan + b, dan titik scatter."""
    from .blackout import metrics
    from .ecd_test import _fit
    if len(y) < 10:
        return None
    yv, pv = y.to_numpy(float), p.to_numpy(float)
    k = max(1, -(-len(yv) // n_scatter))
    return {**metrics(yv, pv, tol=tol), **_fit(yv, pv),
            "scatter": [[round(float(a), 3), round(float(b), 3)] for a, b in zip(pv[::k], yv[::k])]}


def _hyd_setup(cfg: dict, ref: Reference, survey: pd.DataFrame | None, shoe_md: float | None, predict) -> dict:
    """Siapkan reologi, geometri, dan faktor kalibrasi c = APL terukur / APL hidraulika (di kondisi acuan)."""
    pv, yp = cfg.get("pv"), cfg.get("yp")
    rheo = hy.Rheo(float(pv or hy.DEFAULT_PV), float(yp or hy.DEFAULT_YP))
    hole = float(cfg["hole_size"])
    cid = float(cfg.get("casing_id") or hy.casing_id_for(hole))
    name, string = cfg["_string"] if cfg.get("_string") else hy.string_for_hole(hole, cfg.get("preset") or None)
    tvd0 = _tvd_inc(np.array([ref.bit_md]), survey, ref)[0][0]
    loss0, turb = hy.annular_loss(ref.flow, ref.bit_md, ref.mw, rheo, hole, cid, shoe_md, string)
    p_ref = loss0 / (0.052 * tvd0) if tvd0 > 0 else 0.0
    base = cfg.get("base", "ml") if predict is not None else "hyd"
    c = max(ref.apl, 0.05) / p_ref if p_ref > 1e-6 else 1.0     # ECD−MW ≤ 0 terukur (mis. dangkal) tak bisa dikalibrasi
    return {"rheo": rheo, "string": string, "hole_size": hole, "casing_id": cid, "shoe_md": shoe_md, "base": base,
            "pv": rheo.pv, "yp": rheo.yp, "n": round(rheo.n, 3), "K": round(rheo.K, 1), "default_rheo": not (pv and yp),
            "preset": name, "apl_psi_ref": round(loss0, 1), "apl_ppg_ref": round(p_ref, 3), "turbulent_ref": turb,
            "c": round(float(c), 3), "apl_meas_ref": round(ref.apl, 3)}


def forecast(hist: pd.DataFrame, plan: list[dict], predict: Predictor | None = None, survey: pd.DataFrame | None = None,
             ppfg: pd.DataFrame | None = None, shoe_md: float | None = None, th: dict | None = None,
             cfg: dict | None = None, connections: bool = True, both: bool = True, ref: Reference | None = None) -> dict:
    """Ramalan dari data sampai jam T (= akhir `hist`) sepanjang `plan`.
    Hasil: timeline (dengan sambung pipa bila `connections`), continuous (tanpa sambung pipa, bila `both`), ringkasan."""
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    th = {**DEFAULT_TH, **(th or {})}
    ref = ref or reference(hist, predict, cfg)
    res = {"reference": ref.public(), "cfg": cfg, "warnings": list(ref.notes)}
    cfg.pop("_hyd", None)
    use_hyd = cfg.get("hydraulics", "auto")
    use_hyd = bool(cfg.get("pv") and cfg.get("yp")) if use_hyd == "auto" else bool(use_hyd)
    if not use_hyd:
        res["warnings"].append("Hidraulika tidak aktif (PV/YP belum diisi): respons flow memakai pendekatan sementara "
                               f"APL × (Q/Q acuan)^{cfg['flow_exp']}")
    if use_hyd:
        cfg["_hyd"] = _hyd_setup(cfg, ref, survey, shoe_md, predict)
        res["hydraulics"] = {k: v for k, v in cfg["_hyd"].items() if k not in ("rheo", "string")}
        res["hydraulics"]["string"] = [{"name": nm, "od": od, "length": ln, "tj_od": tj} for nm, od, ln, tj, _j in cfg["_hyd"]["string"]]
        if cfg["_hyd"]["default_rheo"]:
            res["warnings"].append(f"PV/YP belum diisi: dipakai contoh PV {hy.DEFAULT_PV:g} cP / YP {hy.DEFAULT_YP:g} lbf/100ft² (respons flow kasar)")
    variants = [("timeline", connections)] + ([("continuous", False)] if both and connections else [])
    for key, conn in variants:
        tl, w = build_timeline(ref, plan, cfg, conn)
        tl = add_band(_margins(evaluate(tl, ref, predict, survey, cfg), ppfg, shoe_md, th), ref.t0)
        res[key] = tl
        res[f"summary_{key}"] = _summary(tl, ref)
        if key == "timeline":
            res["warnings"] += w
    res["summary"] = res["summary_timeline"]
    return res


# ------------------------------------------------------------------ uji mundur

def hold_plan(ref: Reference, hours: float) -> list[dict]:
    """Rencana 'lanjut seperti 1 jam terakhir'. Dengan muatan cutting acuan rata-rata waktu (rop_cut), ROP rencana =
    rop_cut supaya pola bor-berhenti yang sama tidak terbaca sebagai cutting bertambah."""
    if np.isfinite(ref.rop_cut):
        return [{"op": "drill", "hours": hours, "rop": round(ref.rop_cut, 1)}] if ref.rop_cut > 0.5 else [{"op": "circ", "hours": hours}]
    return [{"op": "drill" if ref.rop > 0 else "circ", "hours": hours}]


def plan_from_actual(actual: pd.DataFrame, chunk_h: float = 1.0) -> list[dict]:
    """Rencana kasar dari data yang sebenarnya terjadi (per `chunk_h` jam): untuk uji mundur & isian awal form."""
    fmin = get_settings().flow_min_gpm
    plan = []
    t0 = actual.index[0]
    n = max(1, int(np.ceil((actual.index[-1] - t0).total_seconds() / 3600 / chunk_h)))
    hole_prev = None
    for k in range(n):
        a, b = t0 + pd.Timedelta(hours=k * chunk_h), t0 + pd.Timedelta(hours=(k + 1) * chunk_h)
        c = actual[(actual.index >= a) & (actual.index < b)]
        if c.empty:
            plan.append({"op": "static", "hours": chunk_h})
            continue
        pw = c[c["flow_in"] > fmin]
        hc = c["hole_reached"] if "hole_reached" in c else c["hole_depth"]
        hole_end = float(hc.max())
        hole_prev = hole_prev if hole_prev is not None else float(hc.dropna().iloc[0])
        seg = {"hours": chunk_h, "mw": _med(c["mw"])}
        if len(pw) / len(c) >= 0.3:
            seg.update(flow=_med(pw["flow_in"]), rpm=_med(pw.get("rpm", pd.Series(dtype=float)), 0.0))
            dr = pw[pw.get("rop", 0) > 0]
            if len(dr):
                seg["wob"] = _med(dr.get("wob", pd.Series(dtype=float)))
            if hole_end - hole_prev > 5:
                seg.update(op="drill", to_md=round(hole_end, 1))
            else:
                seg["op"] = "circ"
        else:
            seg["op"] = "static"
        nd = {"flow": 0, "rpm": 0, "wob": 1, "mw": 2, "to_md": 0}
        seg = {k: (round(v, nd[k]) if k in nd else v) for k, v in seg.items() if not (isinstance(v, float) and np.isnan(v))}
        plan.append(seg)
        hole_prev = max(hole_prev, hole_end)
    return plan


def backtest(frame: pd.DataFrame, t_cut: pd.Timestamp, hours: float, predict: Predictor | None,
             survey: pd.DataFrame | None = None, ppfg: pd.DataFrame | None = None, shoe_md: float | None = None,
             plan: list[dict] | None = None, cfg: dict | None = None, th: dict | None = None) -> dict:
    """Pura-pura di jam `t_cut`: data sesudahnya disembunyikan, diramal sepanjang `plan` (default: rencana kasar dari
    data aktual), lalu dibandingkan dengan ECD terukur. Pembanding: 'ECD tetap' (nilai terukur terakhir)."""
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    hist = frame[frame.index <= t_cut]
    actual = frame[(frame.index > t_cut) & (frame.index <= t_cut + pd.Timedelta(hours=hours))]
    if actual.empty:
        raise ValueError("tidak ada data aktual sesudah jam potong")
    cs = connection_stats(hist)
    if cs:
        cfg.update(every_ft=cs["every_ft"], off_min=cs["off_min"])
    plan = plan or plan_from_actual(actual)
    fc = forecast(hist, plan, predict, survey, ppfg, shoe_md, th, cfg, connections=True, both=False)
    tl = fc["timeline"]
    stale = actual["ecd_stale"] if "ecd_stale" in actual else stale_ecd_mask(frame).reindex(actual.index)
    y = actual["ecd"].where(actual["ecd"].between(7, 20) & ~stale.fillna(False).astype(bool)
                           & (actual["flow_in"] > get_settings().flow_min_gpm))
    y = y.dropna()
    hv = hist["ecd"].where(hist["ecd"].between(7, 20) & ~hist.get("ecd_stale", pd.Series(False, index=hist.index)).fillna(False).astype(bool)).dropna()
    met = {"n": int(len(y)), "plan": plan, "cfg_conn": {k: cfg[k] for k in ("every_ft", "off_min")}}
    if len(y) and len(hv):
        p = tl["ecd_circ_all"].reindex(y.index, method="nearest", tolerance=pd.Timedelta(seconds=cfg["step_s"]))
        ok = p.notna()
        last = float(hv.iloc[-1])
        met.update(mae=float((p[ok] - y[ok]).abs().mean()), mae_persist=float((y - last).abs().mean()),
                   ecd_max_actual=float(y.max()), ecd_max_fc=float(p[ok].max()) if ok.any() else None,
                   ecd_last=last)
        met["max_err"] = abs(met["ecd_max_fc"] - met["ecd_max_actual"]) if met["ecd_max_fc"] is not None else None
        met["max_err_persist"] = abs(last - met["ecd_max_actual"])
    return {"forecast": fc, "actual": actual, "metrics": met}
