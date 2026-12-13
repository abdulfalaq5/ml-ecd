"""PPFG dalam Excel yang bukan export Navita Rec 03 (klien 13 Des 2026, LIBO SE 91).

1. Template PPFG manual: "MD atas (ft)", "MD bawah (ft)", PP, SFG, FG min, FG max, Formasi. Dulu diterima sebagai Rec 01
   tanpa satu pun kanal, tanpa pesan bahwa PPFG-nya tidak terbaca.
2. Stress Profile Geomechanics: TVD, PP, FG, SFG, SHMAX tiap 0,5 ft, OBG dengan kolom TVD sendiri di sebelahnya.
   Kedalamannya TVD (RKB), dipetakan ke MD lewat survey saat disimpan. Kolom FG = FG min (cocok dengan tabel ringkasan
   PPFG di file yang sama); FG max dikosongkan karena tidak ada di profilnya."""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

from ..core.ppfg_input import clean_intervals, intervals_to_points
from .parser import EXCEL_EXT, EmptyFile, ParsedTable

HEAD_ROWS = 15
FMT_MANUAL, FMT_PROFILE = "xlsx-ppfg-manual", "xlsx-ppfg-profil"
MANUAL = {"MD ATAS": "md_top", "MD BAWAH": "md_bottom", "PP": "pp", "SFG": "sfg", "FG MIN": "fg_min", "FG MAX": "fg_max",
          "FORMASI": "formation", "FORMATION": "formation"}
PROFILE = {"PP": "pp", "FG": "fg_min", "SFG": "sfg", "SHMAX": "shmax"}


def _h(x) -> str:
    """'MD atas (ft)' → 'MD ATAS'."""
    return re.sub(r"\s+", " ", re.sub(r"\(.*?\)|\[.*?\]", "", x)).strip().upper() if isinstance(x, str) else ""


def _find(df: pd.DataFrame, need: set[str]) -> int | None:
    return next((i for i, r in enumerate(df.head(HEAD_ROWS).itertuples(index=False)) if need <= {_h(x) for x in r}), None)


def _kind(sheets: dict[str, pd.DataFrame]) -> tuple[str, str, int] | None:
    """(jenis, sheet, baris header). Sheet 'Contoh' di template berisi angka contoh: tidak pernah dibaca."""
    for name, df in sheets.items():
        if not name.strip().lower().startswith("contoh") and (i := _find(df, {"MD ATAS", "MD BAWAH"})) is not None:
            return FMT_MANUAL, name, i
    for name, df in sheets.items():
        if (i := _find(df, {"TVD", "PP", "FG", "SFG"})) is not None:
            return FMT_PROFILE, name, i
    return None


def _cell(v, depth: bool = False):
    """Angka yang tersimpan sebagai teks: '8,47' → 8.47; untuk kedalaman '5,526' / '5.526' → 5526."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, str):
        v = v.strip().replace(" ", "")
        if depth and re.fullmatch(r"\d{1,3}[.,]\d{3}", v):
            return re.sub(r"[.,]", "", v)
        if re.fullmatch(r"-?\d+,\d+", v):
            return v.replace(",", ".")
    return v


def _manual(df: pd.DataFrame, i: int, survey: pd.DataFrame | None) -> tuple[pd.DataFrame, int]:
    cols = {MANUAL[h]: j for j, x in enumerate(df.iloc[i]) if (h := _h(x)) in MANUAL}
    rows = []
    for k in range(i + 1, len(df)):
        r = {c: _cell(df.iat[k, j], c.startswith("md_")) for c, j in cols.items()}
        if any(v is not None and str(v).strip() for v in r.values()):
            rows.append({**r, "_row": k + 1})          # nomor baris Excel, supaya pesan salahnya bisa langsung dicari
    if not rows:
        raise EmptyFile("Template PPFG belum diisi: sheet pertama hanya berisi judul kolom")
    iv = clean_intervals(rows)
    return pd.DataFrame(intervals_to_points(iv, survey)), len(iv)


def _profile(df: pd.DataFrame, i: int) -> pd.DataFrame:
    head = [_h(x) for x in df.iloc[i]]
    num = lambda j: pd.to_numeric(df.iloc[i + 1:, j], errors="coerce").reset_index(drop=True)  # noqa: E731
    first = head.index("TVD")
    out = pd.DataFrame({"tvd": num(first), **{c: num(head.index(h)) for h, c in PROFILE.items() if h in head}})
    vals = [c for c in PROFILE.values() if c in out]
    out[vals] = out[vals].where(out[vals] > -999)
    out = out.dropna(subset=["tvd"]).dropna(subset=["pp", "sfg", "fg_min"], how="all").drop_duplicates("tvd").sort_values("tvd")
    if len(out) < 2:
        raise ValueError("Stress Profile: tidak ada baris TVD dengan nilai PP / FG / SFG")
    med = float(out["fg_min"].median())
    if not 4 <= med <= 25:
        raise ValueError(f"Stress Profile: nilai tengah FG {med:g}, bukan ppg. Cek satuan kolom PP / FG / SFG")
    if "OBG" in head:                                    # OBG memakai kolom TVD terdekat di kirinya
        j = head.index("OBG")
        t = max((k for k, h in enumerate(head[:j]) if h == "TVD"), default=first)
        o = pd.DataFrame({"t": num(t), "v": num(j)}).dropna().sort_values("t")
        if len(o) >= 2:
            out["obg"] = np.interp(out["tvd"], o["t"], o["v"], left=np.nan, right=np.nan)
    out.insert(0, "md", out["tvd"])                      # sementara = TVD; dipetakan ke MD di service._depth_ref_check
    return out.reset_index(drop=True)


def read_ppfg_excel(filename: str, content: bytes, survey: pd.DataFrame | None) -> ParsedTable | None:
    """ParsedTable Rec 03 siap simpan, atau None bila bukan salah satu dari dua bentuk di atas."""
    if not filename.lower().endswith(EXCEL_EXT):
        return None
    read = lambda **k: pd.read_excel(io.BytesIO(content), header=None, dtype=object, **k)  # noqa: E731
    hit = _kind(read(sheet_name=None, nrows=HEAD_ROWS))
    if hit is None:
        return None
    fmt, sheet, i = hit
    df = read(sheet_name=sheet)
    pt = ParsedTable(filename, fmt, "depth", 3, {}, [], pd.DataFrame())
    if fmt == FMT_MANUAL:
        pt.data, n = _manual(df, i, survey)
        pt.mapped = {"depth_ref": "MD"}
        pt.notes.append(("info", "Template PPFG manual", f"{n} interval MD dari sheet '{sheet}'"))
    else:
        pt.data = _profile(df, i)
        pt.mapped = {"depth_ref": "TVD", "fg_min": "FG"}
        pt.notes.append(("info", "Stress Profile", f"{len(pt.data)} titik, TVD {pt.data['tvd'].min():,.0f}–{pt.data['tvd'].max():,.0f} ft. "
                         "Kolom FG dibaca sebagai FG min; FG max dikosongkan"))
    return pt
