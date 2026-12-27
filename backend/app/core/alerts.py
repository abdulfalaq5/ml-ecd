"""Tingkat alert (docs Bab 8.4): Normal / Advisory / Warning / Critical / Unavailable + badge Low confidence.

Default = usulan; nilai aktif dibaca dari tabel settings ('thresholds'), diubah lewat persetujuan Drilling Eng + HSE.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from ..models import Setting
from .margins import ecd_at_depth

DEFAULT_THRESHOLDS = {
    "advisory_margin": 0.5, "warning_margin": 0.25, "critical_margin": 0.0,
    "ecd_rise_ppg_5min": 0.2, "warning_persist_min": 2, "stale_min": 10,
    "delta_ecd_ppg": 1.0,   # ΔECD = ECD acuan − MW saat pompa hidup (klien 5 Des: alert bila > 1 ppg)
    # koridor steering di mud weight window realtime (klien 26 Des): ECD P90 ≤ FG min − steer_margin, flow minimum
    # lubang kecil 400–450 gpm, skenario sloughing MW + 0,2 ppg. Khusus koridor; alert tetap memakai warning_margin.
    # Klien 27 Des: lubang 12-1/4" dan 17-1/2" flow minimum 600 gpm (lubang ≥ steer_big_hole_in).
    "steer_margin": 0.15, "steer_flow_min": 400.0, "steer_flow_min_hi": 450.0, "steer_mw_step": 0.2,
    "steer_big_hole_in": 12.0, "steer_flow_min_big": 600.0,
}
LEVEL_ORDER = ["NORMAL", "ADVISORY", "WARNING", "CRITICAL"]
RANK = {"UNAVAILABLE": -1, **{k: i for i, k in enumerate(LEVEL_ORDER)}}


def thresholds(db: Session) -> dict:
    s = db.get(Setting, "thresholds")
    return {**DEFAULT_THRESHOLDS, **(s.value if s else {})}


def classify(df: pd.DataFrame, th: dict, detections: list[dict] | None = None) -> pd.DataFrame:
    """Kolom level + reason per baris. ECD acuan = terukur bila ada, selain itu ECD ⓥ."""
    out = df.copy()
    ecd = out["ecd"].where(out["ecd"].between(7, 20)) if "ecd" in out else pd.Series(np.nan, index=out.index)
    if "ecd_stale" in out:                     # nilai beku saat/selepas pompa mati bukan ECD aktual
        ecd = ecd.where(~out["ecd_stale"].fillna(False).astype(bool))
    out["ecd_ref"] = ecd.fillna(out.get("ecd_pred"))
    if "fg_md" not in out and "fg_bit" in out:          # frame tanpa kolom FG di MD sekarang: FG di bit
        out["fg_md"] = out["fg_bit"]
    m_up = out["margin_up"] if "margin_up" in out else out.get("margin_up_bit", pd.Series(np.nan, index=out.index))
    if "fg_md" in out and "ecd_pred" in out:
        # margin dihitung dari ECD acuan. Klien 28 Des: FG di MD sekarang saja (bit; bit di casing → dasar lubang dengan
        # ECD di sana); titik terlemah open hole yang sudah terlewati tidak dipakai
        e_md = ecd_at_depth(out["ecd_ref"], out["mw"], out["md_k"].to_numpy(float)) if "md_k" in out and "mw" in out else out["ecd_ref"]
        m_up = out["fg_md"] - e_md
        m_low = out["ecd_ref"] - out["lower_bit"]
    else:
        m_low = pd.Series(np.nan, index=out.index)
    margin = pd.concat([m_up, m_low], axis=1).min(axis=1, skipna=True)
    step = out.index.to_series().diff().dt.total_seconds().median()
    step = 30.0 if not np.isfinite(step) or step <= 0 else float(step)   # 1 sampel / data rusak: anggap 30 dtk
    per = max(1, int(th["warning_persist_min"] * 60 / step))
    n5 = max(1, int(300 / step))
    rise = out["ecd_ref"] - out["ecd_ref"].shift(n5)

    lvl = pd.Series("NORMAL", index=out.index, dtype=object)
    reason = pd.Series("", index=out.index, dtype=object)
    adv = (margin <= th["advisory_margin"]) | (rise > th["ecd_rise_ppg_5min"])
    warn = (margin <= th["warning_margin"]).rolling(per, min_periods=per).min().fillna(0).astype(bool)
    crit = margin <= th["critical_margin"]
    lvl[adv] = "ADVISORY"
    reason[adv] = np.where(rise[adv] > th["ecd_rise_ppg_5min"], "ECD naik cepat", "margin ≤ batas advisory")
    lvl[warn] = "WARNING"
    reason[warn] = "margin ≤ batas warning (menetap)"
    lvl[crit] = "CRITICAL"
    reason[crit] = "margin ≤ 0"

    # pompa hidup tetapi tidak ada ECD acuan (tanpa PWD dan ECD ⓥ tak bisa dihitung) -> UNAVAILABLE, bukan NORMAL
    pumps_on = out["state"].isin(["DRILL_ROT", "SLIDE", "REAM", "WASH", "CIRC"]) if "state" in out else pd.Series(False, index=out.index)
    unav = pumps_on & out["ecd_ref"].isna() & (lvl == "NORMAL")
    lvl[unav] = "UNAVAILABLE"
    if "mw" in out:
        reason[unav] = np.where(out["mw"][unav].isna(), "ECD ⓥ tidak tersedia: MW (Rec 04) kosong", "ECD ⓥ tidak tersedia: model/fitur wajib")
    else:
        reason[unav] = "ECD ⓥ tidak tersedia"

    # ΔECD = ECD acuan − MW (pompa hidup). Tidak butuh PPFG, jadi tetap jalan di sumur tanpa PPFG.
    if "mw" in out:
        out["delta_ecd"] = (out["ecd_ref"] - out["mw"]).where(pumps_on)
        big = (out["delta_ecd"] > th["delta_ecd_ppg"]) & (lvl == "NORMAL")
        lvl[big] = "ADVISORY"
        reason[big] = "ΔECD (ECD − MW) > batas"
    else:
        out["delta_ecd"] = np.nan

    # pumps off: yang dibandingkan MW vs batas bawah
    if "margin_static" in out and "state" in out:
        off = ~out["state"].isin(["DRILL_ROT", "SLIDE", "REAM", "WASH", "CIRC"])
        bad = off & (out["margin_static"] < 0)
        lvl[bad & (lvl != "CRITICAL")] = "WARNING"
        reason[bad] = "pumps off: MW < batas bawah"

    if detections:
        active = []
        for d in detections:
            a, b = pd.Timestamp(d["start"]), pd.Timestamp(d["end"])
            sl = (out.index >= a) & (out.index <= b + pd.Timedelta(minutes=15))
            active.append(sl)
            new = RANK[d["level"]]
            upd = sl & (lvl.map(RANK) < new).to_numpy()
            lvl[upd] = d["level"]
            reason[upd] = d["label"]
            if d.get("no_pwd"):                # loss tanpa PWD: ECD ⓥ (kolom penuh) bisa lebih tinggi dari tekanan nyata
                reason[sl & (reason == d["label"]).to_numpy()] = d["label"] + " — tanpa PWD: tekanan nyata bisa < ECD ⓥ, cek margin ke PP"
        if len(active) >= 2:
            cnt = np.sum(np.vstack(active), axis=0)
            corr = (cnt >= 2) & (lvl.map(RANK) < 2).to_numpy()
            lvl[corr] = "WARNING"
            reason[corr] = "≥ 2 indikator terkorroborasi"

    out["margin_min"] = margin
    out["level"] = lvl
    out["reason"] = reason
    low = pd.Series(False, index=out.index)
    if "ood" in out:
        low |= out["ood"].fillna(False).astype(bool)
    if "missing_feat" in out:
        low |= out["missing_feat"].fillna(0) > 0
    out["low_conf"] = low
    return out
