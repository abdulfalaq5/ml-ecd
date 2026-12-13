"""RPM & torque Rec 01 / 02: pilih kanal yang benar-benar hidup, seragamkan satuan, kosongkan kanal mati.

Temuan 13 Des 2026 dari file mentah klien (keduanya fitur model; RPM juga menentukan rotary vs slide):
- kanal utama selalu 0 sementara nilainya ada di kanal lain: KIRA 003 (SURFRPM), KB 579 (kolom RPM & TORQUE kedua)
- semua kanal 0 sepanjang file walau sumur dibor: BEKA-253, MINAS 2203, LIBO SE 91 → kosong, bukan "0 rpm"
- TORQUE berisi ft·lb walau header menulis kft.lb (AMPUH 0036, AMPUH 035) atau ft-lbs (KOPAR 51); BEKA 00257 berganti
  satuan di tengah file. Header tidak bisa dipegang, jadi satuan diputuskan dari besar nilainya.

Bukti "mati" harus kuat (lubang maju dan pompa hidup berjam-jam): file pendek atau slide-only dibiarkan apa adanya."""
from __future__ import annotations

import numpy as np
import pandas as pd

# TONTORQUE (tong), CRPM / TRPM / RPMIMP (collar, turbin, impeller MWD) bukan putaran / torque string di permukaan
RPM_TAGS = {"RPM", "RPMA", "SURFRPM", "SRPM", "TDRPM", "TDS", "SURFACE RPM", "TOP-DRIVE RPM", "RPM SPARE"}
TORQUE_TAGS = {"TORQUE", "TORQA", "TQA", "TDTORQUE", "TDQ", "ROTARY TORQUE", "ROTARY TORQUE (KFT-LB)", "TOP-DRIVE TORQUE"}
ALIVE = {"rpm": 5.0, "torque": 0.5}     # rpm · kft·lb
ALIVE_FRAC = 0.005                      # ≥ 0,5% baris pompa hidup (BEKA-253: beberapa detik 61 rpm dari 2 hari = tetap mati)
MIN_ADV_FT, MIN_HOURS = 300.0, 2.0
FTLB_MIN = 100.0                        # kft·lb di lapangan ini ≤ 60; torque string berputar dalam ft·lb ratusan ke atas
TORQUE_MAX = 60.0                       # kft·lb (batas QC mnemonics.yaml)
BLOCK_H, BLOCK_FT, BLOCK_N = 1, 100, 10


def _drilling(df: pd.DataFrame) -> tuple[pd.Series, bool]:
    """(baris pompa hidup, cukup bukti bahwa file ini memuat pengeboran sungguhan)."""
    on = df["flow_in"] > 200 if "flow_in" in df and (df["flow_in"] > 200).any() else pd.Series(True, index=df.index)
    h = df["hole_depth"][on].dropna() if "hole_depth" in df else pd.Series(dtype=float)
    if len(h) < 100:
        return on, False
    adv = float(h.quantile(0.99) - h.quantile(0.01))
    if "ts" in df:
        dt = df["ts"].diff().dt.total_seconds().clip(upper=60)
        hours = float(dt[on].sum()) / 3600
    else:
        hours = np.inf
    return on, adv >= MIN_ADV_FT and hours >= MIN_HOURS


def _alive(v: pd.Series, on: pd.Series, canon: str) -> bool:
    x = v[on].dropna()
    return len(x) > 0 and float((x > ALIVE[canon]).mean()) >= ALIVE_FRAC


def torque_to_kft(tq: pd.Series, rpm: pd.Series | None, key: pd.Series) -> tuple[pd.Series, int]:
    """Satuan per blok (`key`: jam / 100 ft) dari median torque saat string berputar. Blok tanpa putaran mengikuti blok
    terdekat yang sudah pasti. Return (torque kft·lb, jumlah baris yang dikonversi)."""
    if not (tq > TORQUE_MAX).any():
        return tq, 0
    turning = tq > 0 if rpm is None or not (rpm > 5).any() else (rpm > 5) & (tq > 0)
    g = tq[turning].groupby(key[turning]).agg(["median", "size"])
    g = g[g["size"] >= BLOCK_N]["median"]
    blocks = pd.Series(np.nan, index=np.sort(key.dropna().unique()))
    blocks.loc[g.index] = (g > FTLB_MIN).astype(float)
    ftlb = key.map(blocks.ffill().bfill()).fillna(0) > 0
    ftlb |= tq > TORQUE_MAX              # sisa baris di blok kft·lb: mustahil sebagai kft·lb
    out = tq.where(~ftlb, tq / 1000)
    return out.where(~(out > TORQUE_MAX)), int((ftlb & (tq > 0)).sum())


def fix_rotary(df: pd.DataFrame, candidates: dict[str, dict[str, pd.Series]], mapped: dict[str, str]) -> list[tuple[str, str, str]]:
    """Ubah `df` (kanonik, kolom rpm / torque) di tempat. candidates: kanon → {nama kolom: nilai}; return catatan QC."""
    notes: list[tuple[str, str, str]] = []
    if df.empty:
        return notes
    on, drilled = _drilling(df)
    key = df["ts"].dt.floor(f"{BLOCK_H}h") if "ts" in df else (df["md"] // BLOCK_FT if "md" in df else None)
    for c, name in (("rpm", "RPM"), ("torque", "Torque")):
        if c in df and _alive(df[c], on, c):
            continue
        # kanal pengganti: yang hidup dengan nilai terbanyak
        alt = {n: v for n, v in candidates.get(c, {}).items() if n != mapped.get(c) and _alive(v.reindex(df.index), on, c)}
        if alt:
            n = max(alt, key=lambda k: float((alt[k].reindex(df.index)[on] > ALIVE[c]).mean()))
            old = mapped.get(c)
            df[c] = alt[n].reindex(df.index)
            mapped[c] = n
            notes.append(("info", f"{name} dari kanal lain", f"kanal {old or '—'} kosong / 0 sepanjang file → dipakai {n}"))
        elif c in df and drilled and df[c].notna().any():
            df[c] = np.nan
            notes.append(("warn", f"{name} mati di file ini", f"{name} 0 sepanjang pengeboran di semua kanal: dianggap kosong, bukan "
                          "0. Bila Rec 02 punya kanal ini, nilainya dipakai. Kalau tidak, cek di Navita dan export ulang"))
    if key is not None:
        for c in ("torque", "torque_max"):
            if c in df and df[c].notna().any():
                df[c], k = torque_to_kft(df[c], df.get("rpm"), key)
                if k:
                    notes.append(("info", "Torque berisi ft·lb", f"{c}: {k:,} baris berisi ft·lb (di luar kemungkinan kft·lb) → dibagi 1.000"))
    return notes
