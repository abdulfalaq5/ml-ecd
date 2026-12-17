"""Wellplan / Directional Plan (rencana lintasan) untuk perbandingan plan vs aktual di Casing Readiness (klien 17 Des).

Format yang dikenal: SLB "Proposal Geodetic Report" (Def Plan) xlsx, sheet pertama berisi tabel
Comments | MD | Incl | Azim | TVD | … | DLS | …  (urutan kolom berbeda per file: KOTABATAK vs BEKA00258/0259).
Kolom Comments berisi titik penting: casing point, KOP / EOC, dan top formasi (T_TET0, T_BK1950, …).
Sperry (klien 18 Des, SIKL26_01): tab "… Rev A0" di dalam .xlsm Drilling Parameter, judul "Survey Report", kolom
Comments | MD | Inc | Azi | TVD. File itu juga punya tab "Distance to Plan" (survey AKTUAL dengan kolom MD/Inc/Azi), jadi
tab dipilih dengan skor, bukan tab pertama yang punya kolom MD/Inc/Azi.

Plan TIDAK disimpan sebagai survey (Rec 07): survey = lintasan aktual, dipakai TVD / ECD / remap PPFG. Plan disimpan
terpisah di Well.well_plan. DLS dihitung ulang dari Incl/Azim (minimum curvature) supaya sama dengan aktual."""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

PLAN_MARK = re.compile(r"\(def plan\)|proposal\s+(geodetic|report)|directional\s+(plan|proposal)|well\s*plan", re.I)
# komentar yang bukan formasi
_B, _E = r"(?<![a-z])", r"(?![a-z])"     # batas kata tanpa '_' (TD_041226, KOP#2)
_GEOM = re.compile(r"tie.?in|ground|conductor|casing|\bcsg|liner|start|end|hold|build|drop|turn|nudge|tangent|landing|target|section|shoe|"
                   + "|".join(f"{_B}{w}{_E}" for w in ("kop", "eoc", "eob", "eod", "sob", "eot", "lp", "td", "pp")), re.I)
_CASING = re.compile(r"casing|\bcsg|liner|conductor", re.I)
_FORM = re.compile(r"^T_[A-Z0-9]")                                   # kode top formasi (T_BK3700 - Target BK37 tetap formasi)
_TOOL = re.compile(r"mwd|gyro|hrgm|\bifr\b|\bsag\b|error model|survey tool", re.I)   # program survey Sperry, bukan marker
_SHEET_GOOD = re.compile(r"plan|proposal|\brev\b|\bdef\b", re.I)
_SHEET_BAD = re.compile(r"distance|actual|daily|progress|\bqc\b|parameter", re.I)


def _h(x) -> str:
    return re.sub(r"\s+", " ", str(x)).strip().lower() if x is not None and not (isinstance(x, float) and np.isnan(x)) else ""


def _num(x):
    try:
        v = float(x)
        return v if np.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def looks_like_plan(sheets: dict[str, pd.DataFrame]) -> bool:
    """Judul di atas tabel menandai rencana (Def Plan / Proposal), bukan survey aktual."""
    for df in sheets.values():
        top = " ".join(_h(x) for x in df.head(6).to_numpy().ravel() if x is not None)
        if PLAN_MARK.search(top):
            return True
    return False


def _header(df: pd.DataFrame) -> tuple[int, dict] | None:
    for i, row in enumerate(df.head(60).itertuples(index=False)):
        cols = {}
        for j, c in enumerate(row):
            h = _h(c)
            if not h:
                continue
            if h.startswith("md") or h.startswith("measured depth"):
                cols.setdefault("md", j)
            elif h.startswith("incl") or h.startswith("inc"):
                cols.setdefault("inc", j)
            elif h.startswith("azim") or h.startswith("azi"):
                cols.setdefault("azi", j)
            elif h.startswith("tvd") and "tvdss" not in h and "ss" not in h.split("(")[0]:
                cols.setdefault("tvd", j)
            elif h.startswith("comment") or h.startswith("remark") or h.startswith("marker"):
                cols.setdefault("note", j)
        if {"md", "inc", "azi"} <= cols.keys():
            return i, cols
    return None


def min_curv(md: np.ndarray, inc: np.ndarray, azi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """DLS (°/100 ft) dan TVD (ft) dari MD/Incl/Azim (minimum curvature)."""
    i1, i2 = np.radians(inc[:-1]), np.radians(inc[1:])
    da = np.radians(azi[1:] - azi[:-1])
    cosd = np.clip(np.cos(i2 - i1) - np.sin(i1) * np.sin(i2) * (1 - np.cos(da)), -1, 1)
    dog = np.arccos(cosd)
    dmd = np.diff(md)
    dls = np.concatenate([[0.0], np.where(dmd > 0, np.degrees(dog) / np.where(dmd > 0, dmd, 1) * 100, 0.0)])
    rf = np.where(dog > 1e-9, 2 / np.where(dog > 1e-9, dog, 1) * np.tan(dog / 2), 1.0)
    tvd = np.concatenate([[0.0], np.cumsum(dmd / 2 * (np.cos(i1) + np.cos(i2)) * rf)]) + 0.0
    return dls, tvd


def parse_plan(content: bytes, filename: str) -> dict:
    """xlsx/xls → {well, name, points[{md,inc,azi,tvd,dls}], markers[{md,tvd,name,kind}]}. ValueError bila tidak dikenali."""
    if not filename.lower().endswith((".xlsx", ".xlsm", ".xls")):
        raise ValueError("Wellplan: upload file Excel (Directional Plan / Proposal dari DD)")
    sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None, dtype=object)
    best = None
    for sname, df in sheets.items():
        hit = _header(df)
        if not hit:
            continue
        i, c = hit
        meta = {}
        for row in df.head(i).itertuples(index=False):
            cells = [x for x in row if _h(x)]
            for k, v in zip(cells[::2], cells[1::2]):
                meta[_h(k).rstrip(":")] = str(v).strip()
        pts, marks = [], []
        started = False
        for row in df.iloc[i + 1:].itertuples(index=False):
            md, inc, azi = _num(row[c["md"]]), _num(row[c["inc"]]), _num(row[c["azi"]])
            if md is None or inc is None or azi is None:
                if started:
                    break        # tabel lain di bawahnya (ringkasan casing / error model)
                continue
            if pts and md <= pts[-1]["md"]:
                break
            started = True
            tvd = _num(row[c["tvd"]]) if "tvd" in c else None
            pts.append({"md": md, "inc": inc, "azi": azi, "tvd": tvd})
            note = str(row[c["note"]]).strip() if "note" in c and _h(row[c["note"]]) else ""
            if note:
                name = re.sub(r"\s+", " ", note)
                # program survey Sperry ("3_MWD+HRGM+AX+Sag (1)") dibuang, juga bila digabung: "9-5/8\" Surface Casing - 3_MWD+…"
                name = " - ".join(x for x in re.split(r"\s+-\s+", name) if _FORM.match(x) or not _TOOL.search(x)).strip()
                if not name:
                    continue
                kind = "casing" if _CASING.search(name) else "formation" if _FORM.match(name) else "point" if _GEOM.search(name) else "formation"
                marks.append({"md": round(md, 1), "tvd": None if tvd is None else round(tvd, 1), "name": name[:60], "kind": kind})
        if len(pts) < 3:
            continue
        md = np.array([p["md"] for p in pts])
        dls, tvd_mc = min_curv(md, np.array([p["inc"] for p in pts]), np.array([p["azi"] for p in pts]))
        for p, d, t in zip(pts, dls, tvd_mc):
            p["dls"] = round(float(d), 3)
            p["tvd"] = round(p["tvd"] if p["tvd"] is not None else float(t), 1)
            p["md"], p["inc"], p["azi"] = round(p["md"], 1), round(p["inc"], 3), round(p["azi"], 3)
        for m in marks:
            if m["tvd"] is None:
                m["tvd"] = round(float(np.interp(m["md"], md, [p["tvd"] for p in pts])), 1)
        res = {"filename": filename, "sheet": str(sname), "well": meta.get("well") or meta.get("borehole"),
               "name": meta.get("survey name") or meta.get("plan name") or meta.get("name"),
               "date": meta.get("survey date") or meta.get("report date"), "points": pts, "markers": marks, "md_max": pts[-1]["md"]}
        top = " ".join(_h(x) for x in df.head(max(i, 6)).to_numpy().ravel() if x is not None)
        score = (3 * bool(_SHEET_GOOD.search(str(sname))) - 5 * bool(_SHEET_BAD.search(str(sname))) + 3 * bool(PLAN_MARK.search(top))
                 + 2 * (pts[0]["md"] <= 100) + (len(marks) >= 2) + min(len(pts) / 100, 1.0))
        if best is None or score > best[0]:
            best = (score, res)
    if best:
        return best[1]
    raise ValueError("Wellplan tidak dikenali: butuh tabel dengan kolom MD, Incl, Azim (mis. Proposal Geodetic Report dari DD)")


def frame(plan: dict | None) -> pd.DataFrame:
    if not plan or not plan.get("points"):
        return pd.DataFrame(columns=["md", "inc", "azi", "tvd", "dls"])
    return pd.DataFrame(plan["points"])[["md", "inc", "azi", "tvd", "dls"]]
