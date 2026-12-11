"""Export Navita Rec 03 (PPFG) / Rec 04 (MW) yang kolom DEPTH-nya berisi TVD, bukan MD.

Ditemukan di paket data klien 11 Des 2026: MINAS-2203 (TD 4.706 ft MD = 2.134 ft TVD) menulis MW & PPFG hanya sampai
DEPTH 2.133 ft dengan TVD = DEPTH dan MDPPFG kosong. Dibaca sebagai MD, MW section lateral dan PPFG salah tempat.
Seluruh sistem memakai MD, jadi data dipetakan ke MD lewat survey sumur saat ingest.

Kolom TVD saja tidak cukup sebagai tanda: Rec 04 Navita SELALU menulis TVD = DEPTH, juga bila DEPTH memang MD
(GW339, AMPUH-035). Karena itu Rec 04 diputuskan dari kedalaman maksimumnya terhadap ujung survey (MD atau TVD)."""
from __future__ import annotations

import numpy as np
import pandas as pd

GRID_FT = 1.0
MIN_GAP_FT = 10.0       # MD − TVD di ujung survey lebih kecil dari ini: TVD ≈ MD, tidak perlu dipetakan
MIN_COS = 0.2           # ekstrapolasi di bawah survey hanya bila inklinasi terakhir < ±78°


def _survey(sv: pd.DataFrame | None) -> pd.DataFrame | None:
    if sv is None or sv.empty:
        return None
    s = sv.dropna(subset=["md", "tvd"]).sort_values("md").drop_duplicates("md")
    if len(s) < 2:
        return None
    if s["md"].iloc[0] > 0:
        s = pd.concat([pd.DataFrame([{"md": 0.0, "tvd": 0.0, "inc": 0.0}]), s], ignore_index=True)
    return s.reset_index(drop=True)


def depth_equals_tvd(df: pd.DataFrame) -> bool:
    """TVD = DEPTH di (hampir) semua baris."""
    if "tvd" not in df or df.empty or df["tvd"].isna().any():
        return False
    return bool(((df["md"] - df["tvd"]).abs() < 0.6).mean() >= 0.99)


def detect(record: int, df: pd.DataFrame, sv: pd.DataFrame | None, has_md_col: bool = False) -> str:
    """'TVD' = kolom kedalaman berisi TVD · 'MD' · '?' = belum bisa diputuskan (survey belum ada)."""
    if has_md_col or record not in (3, 4) or len(df) < 2 or not depth_equals_tvd(df):
        return "MD"
    s = _survey(sv)
    if s is None:
        return "?"
    md_end, tvd_end = float(s["md"].iloc[-1]), float(s["tvd"].max())
    if md_end - float(s["tvd"].iloc[-1]) < MIN_GAP_FT:
        return "MD"
    top = float(df["md"].max())
    tol = min(max(3.0, 0.002 * top), (md_end - tvd_end) / 2)
    near_md, near_tvd = abs(top - md_end) <= tol, abs(top - tvd_end) <= tol
    if near_md:
        return "MD"
    # PPFG yang MD-nya kosong dan TVD = DEPTH di sumur miring: hanya TVD yang benar (profil bisa lebih dalam dari lubang)
    return "TVD" if near_tvd or record == 3 else "MD"


def to_md(record: int, df: pd.DataFrame, sv: pd.DataFrame) -> pd.DataFrame:
    """Baris berbasis TVD → baris berbasis MD (grid 1 ft). Tiap MD mengambil nilai di TVD-nya, jadi section horizontal
    (TVD hampir tetap sepanjang ribuan ft MD) terisi penuh. MW: step, memakai TVD terdalam yang sudah dicapai."""
    s = _survey(sv)
    if s is None:
        return df
    src = df.drop(columns="md").dropna(subset=["tvd"]).drop_duplicates("tvd").sort_values("tvd").reset_index(drop=True)
    smd, stvd = s["md"].to_numpy(float), s["tvd"].to_numpy(float)
    z = src["tvd"].to_numpy(float)
    inc = float(s["inc"].iloc[-1]) if "inc" in s and pd.notna(s["inc"].iloc[-1]) else 0.0
    cos = float(np.cos(np.radians(inc)))
    if z[-1] > stvd.max() + 0.5 and cos > MIN_COS:
        smd = np.append(smd, smd[-1] + (z[-1] - stvd[-1]) / cos)
        stvd = np.append(stvd, z[-1])
    grid = np.unique(np.append(np.arange(0.0, smd[-1], GRID_FT), smd[-1]))
    tvd = np.interp(grid, smd, stvd)
    if record == 4:
        # titik ganti MW ikut disimpan persis supaya pemetaan ulang (survey baru) tidak menggesernya
        ch = z[np.flatnonzero(src["mw"].diff().fillna(1).to_numpy() != 0)]
        run = np.maximum.accumulate(stvd)
        keep = np.append(True, np.diff(run) > 1e-6)
        cm = np.interp(ch[ch <= run[-1]], run[keep], smd[keep])
        grid = np.concatenate([cm, grid])
        tvd = np.concatenate([ch[ch <= run[-1]], tvd])
        o = np.argsort(grid, kind="stable")
        grid, tvd = grid[o], np.maximum.accumulate(tvd[o])
        i = np.searchsorted(z, tvd + 1e-6, side="right") - 1
        ok = i >= 0
        out = src.iloc[i[ok]].reset_index(drop=True)
    else:
        ok = (tvd >= z[0]) & (tvd <= z[-1] + GRID_FT)
        j = np.searchsorted(z, tvd[ok]).clip(1, len(z) - 1)
        near = np.where(tvd[ok] - z[j - 1] <= z[j] - tvd[ok], j - 1, j)
        out = src.iloc[near].reset_index(drop=True)
        for c in out.select_dtypes("number").columns:
            v = src[c].notna().to_numpy()
            if c != "tvd" and v.sum() >= 2:
                out[c] = np.where(out[c].notna(), np.interp(tvd[ok], z[v], src[c].to_numpy(float)[v]), np.nan)
    out["tvd"] = np.round(tvd[ok], 2)
    out.insert(0, "md", np.round(grid[ok], 2))
    return out.drop_duplicates("md").reset_index(drop=True)
