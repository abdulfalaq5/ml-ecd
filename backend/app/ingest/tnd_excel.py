"""Excel Torque & Drag (klien 24 Des) → kurva acuan hookload vs depth di Trip Performance.

Dua format yang dikirim klien:
1. Workbook T&D (.xlsm, mis. P_MINA26_0002HW / P_BEKA26_0013HW):
   - sheet "Tripping Load Analysis": Bit Depth + kolom "CSG 0.3 OPH 0.3 Trip IN/Out" per friction factor + "Rotate Off Bottom";
   - sheet "Drilling Data": Depth, Slack Off / Rotating / Pick/Up Weight saat drilling (aktual);
   - sheet "Tripping  Data": Trip Depth, Trip#n Slack off / Pick Up (catatan trip aktual).
2. WellPlan "Drag" (.xlsx, mis. P_PUDU26_02 12.25in Roadmap): blok per friction factor, masing-masing
   "Run Measured Depth using:", "Tripping In using:", "Tripping Out using:", "Rotating Off Bottom using:" …,
   baris berikutnya "open hole friction factor: 0.30", lalu satuan "(ft)" / "(kip)". Baris "Calibrate"
   (PICK UP / SLACK OFF / ROTATE) = geseran model ke sensor rig → dipakai sebagai offset awal.

Tidak bergantung nama sheet: setiap sheet dipindai untuk pola header di atas. Satuan beban: 1000 lbf / kip / klb = klb,
lbf dibagi 1000.
"""
from __future__ import annotations

import io
import math
import re

import openpyxl

OPS_MODEL = (("TRIP IN", "TIH"), ("TRIPPING IN", "TIH"), ("TRIP OUT", "TOH"), ("TRIPPING OUT", "TOH"),
             ("ROTATE OFF BOTTOM", "ROB"), ("ROTATING OFF BOTTOM", "ROB"))
DRILL = (("SLACK OFF", "SO"), ("ROTATING", "ROT"), ("PICK/UP", "PU"), ("PICK UP", "PU"))
MAX_ROWS = 5000
MD_MAX, KLB_MAX = 40000.0, 3000.0


def _s(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip().upper() if v is not None else ""


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        try:
            x = float(str(v).replace(",", ".").strip())
        except ValueError:
            return None
    return x if math.isfinite(x) else None


def _scale(unit: str) -> float:
    u = _s(unit).strip("() ")
    if not u or "1000" in u or "KIP" in u or "KLB" in u:
        return 1.0
    if u in ("LBF", "LB", "LBS"):
        return 0.001
    return 1.0


def _is_force(unit) -> bool:
    """Kolom beban (1000 lbf, kip, klb); kolom torsi (ft-lbf, ft-kip, kN·m) ditolak."""
    u = _s(unit)
    return not ("FT" in u or "N.M" in u or "NM" in u.replace(" ", ""))


def _op(label: str, table: tuple) -> str | None:
    s = _s(label)
    for k, op in table:
        if k in s:
            return op
    return None


def _ff(label: str, key: str) -> float | None:
    m = re.search(key + r"\D{0,30}?(\d+(?:[.,]\d+)?)", _s(label))
    return float(m.group(1).replace(",", ".")) if m else None


def _pts(rows: list, i0: int, cmd: int, cv: int, scale: float) -> list:
    out = []
    for r in rows[i0:]:
        md = _num(r[cmd]) if cmd < len(r) else None
        v = _num(r[cv]) if cv < len(r) else None
        if md is None and v is None and out:
            # baris kosong setelah data = akhir tabel (sel kosong di tengah tabel Drilling Data tetap dilewati)
            if not any(_num(x) is not None for x in r[: max(cmd, cv) + 1]):
                break
            continue
        if md is None or v is None:
            continue
        v *= scale
        if 0 <= md <= MD_MAX and 0 <= v <= KLB_MAX:
            out.append([round(md, 1), round(v, 2)])
    return out


def _sheet_curves(rows: list) -> tuple[list, dict]:
    curves, calib = [], {}
    n = len(rows)
    for i, r in enumerate(rows):
        cells = [_s(v) for v in r]
        nxt = rows[i + 1] if i + 1 < n else ()
        # 1. Tripping Load Analysis: "Bit Depth" + kolom Trip IN / Trip Out / Rotate Off Bottom
        if "BIT DEPTH" in cells and any(_op(c, OPS_MODEL) for c in cells):
            cmd = cells.index("BIT DEPTH")
            for j, c in enumerate(cells):
                op = _op(c, OPS_MODEL) if j != cmd else None
                unit = nxt[j] if j < len(nxt) else None
                if op and _is_force(unit):
                    pts = _pts(rows, i + 1, cmd, j, _scale(unit))
                    if len(pts) >= 2:
                        curves.append({"kind": "model", "op": op, "ff": _ff(c, "OPH"), "ff_csg": _ff(c, "CSG"),
                                       "label": str(r[j]).strip(), "pts": pts})
            continue
        # 2. WellPlan: "Run Measured Depth using:" per blok friction factor
        if any(c.startswith("RUN MEASURED DEPTH") for c in cells):
            starts = [j for j, c in enumerate(cells) if c.startswith("RUN MEASURED DEPTH")]
            units = rows[i + 2] if i + 2 < n else ()
            for k, cmd in enumerate(starts):
                end = starts[k + 1] if k + 1 < len(starts) else len(cells)
                for j in range(cmd + 1, end):
                    if not cells[j]:
                        break
                    op = _op(cells[j], OPS_MODEL)
                    unit = units[j] if j < len(units) else None
                    if not op or "BUCKLE" in cells[j] or "YIELD" in cells[j] or not _is_force(unit):
                        continue
                    ffl = str(nxt[j]) if j < len(nxt) and nxt[j] is not None else ""
                    pts = _pts(rows, i + 3, cmd, j, _scale(unit))
                    if len(pts) >= 2:
                        ff = _ff(ffl, "FRICTION FACTOR")
                        name = {"TIH": "Trip In", "TOH": "Trip Out", "ROB": "Rotate Off Bottom"}[op]
                        curves.append({"kind": "model", "op": op, "ff": ff, "ff_csg": None,
                                       "label": f"{name} FF {ff:.2f}" if ff is not None else name, "pts": pts})
            continue
        # 3. Drilling Data: Depth + Slack Off / Rotating / Pick/Up Weight (aktual saat drilling)
        if "DEPTH" in cells and any("WEIGHT" in c and _op(c, DRILL) for c in cells):
            cmd = cells.index("DEPTH")
            for j, c in enumerate(cells):
                op = _op(c, DRILL) if "WEIGHT" in c else None
                if op:
                    pts = _pts(rows, i + 1, cmd, j, 1.0)
                    if pts:
                        curves.append({"kind": "drill", "op": op, "ff": None, "ff_csg": None,
                                       "label": {"SO": "SO drilling", "ROT": "ROT drilling", "PU": "PU drilling"}[op], "pts": pts})
            continue
        # 4. Tripping Data: tiap "Trip Depth" diikuti kolom "Trip#n Slack off" / "Trip#n Pick Up"
        if "TRIP DEPTH" in cells:
            starts = [j for j, c in enumerate(cells) if c == "TRIP DEPTH"]
            for k, cmd in enumerate(starts):
                end = starts[k + 1] if k + 1 < len(starts) else len(cells)
                for j in range(cmd + 1, end):
                    op = "TIH" if "SLACK" in cells[j] else "TOH" if "PICK" in cells[j] else None
                    if op:
                        pts = _pts(rows, i + 1, cmd, j, 1.0)
                        if pts:
                            curves.append({"kind": "trip", "op": op, "ff": None, "ff_csg": None, "label": str(r[j]).strip(), "pts": pts})
            continue
        # 5. WellPlan Calibrate: header PICK UP / SLACK OFF / ROTATE, angka di baris berikutnya
        if cells and cells[0] == "CALIBRATE":
            for j, c in enumerate(cells):
                key = {"PICK UP": "TOH", "SLACK OFF": "TIH", "ROTATE": "ROB"}.get(c)
                v = _num(nxt[j]) if key and j < len(nxt) else None
                if key and v is not None:
                    calib[key] = v
    return curves, calib


def _meta(rows: list) -> dict:
    out = {}
    for r in rows[:120]:
        cells = [_s(v) for v in r]
        for j, c in enumerate(cells):
            if c in ("WELL:", "WELL") and "well" not in out:
                rest = [v for v in r[j + 1:] if v not in (None, "")]
                if rest:
                    out["well"] = str(rest[0]).strip()[:120]
    return out


def _hole_size(filename: str) -> float | None:
    m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*(?:in\b|in[_\s]|\"|'')", filename, re.I)
    return float(m.group(1)) if m and 3 <= float(m.group(1)) <= 36 else None


def parse(content: bytes, filename: str = "tnd.xlsx") -> dict:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"bukan file Excel (.xlsx / .xlsm): {e}") from None
    curves, calib, meta, fmt = [], {}, {}, None
    try:
        for ws in wb.worksheets:
            rows = []
            for k, r in enumerate(ws.iter_rows(values_only=True)):
                if k >= MAX_ROWS:
                    break
                rows.append(tuple(r))
            c, cal = _sheet_curves(rows)
            if any(x["kind"] == "model" for x in c):
                fmt = fmt or ("wellplan" if any(_s(v).startswith("RUN MEASURED DEPTH") for r in rows[:40] for v in r) else "tnd-workbook")
            curves += c
            calib.update(cal)
            for k, v in _meta(rows).items():
                meta.setdefault(k, v)
    finally:
        wb.close()
    if not any(x["kind"] == "model" for x in curves):
        raise ValueError("tidak ada tabel model T&D (kolom Bit Depth + Trip In / Trip Out, atau WellPlan 'Run Measured Depth')")
    mds = [p[0] for x in curves for p in x["pts"]]
    return {"fmt": fmt, "well": meta.get("well"), "hole_size": _hole_size(filename), "calibrate": calib,
            "md_min": min(mds), "md_max": max(mds), "curves": curves}
