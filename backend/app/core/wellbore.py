"""Wellbore geometry per sumur (klien 29 Nov: format "Actual Wellbore Geometry" seperti laporan WBG lapangan).

Dua tabel:
  holes   (Hole Profile) : [{name, diameter, start_md, end_md}]       diameter kosong = air gap / water depth (offshore)
  casings (Tubulars)     : [{name, od, id, weight, grade, top_md, shoe_md}]

Turunan:
  - rathole per casing = shoe MD → end MD lubang tempat casing itu di-set (bila shoe lebih dangkal). Rathole pendek
    (shoe track, ±10–15 ft) normal; ≥ RATHOLE_MIN_FT ditandai sebagai kandidat zona studi rathole (mis. GW339 297 ft).
  - usulan data section (core/sections.py): satu baris per lubang, shoe/ID = casing terdalam yang sudah terpasang di
    atas lubang itu. Kolom yang tidak ada di WBG (preset, PV/YP, offset PWD, berlaku sejak) diambil dari section lama.
  - sumur tanpa WBG: geometri diturunkan dari data section (OD casing dari ukuran lubang nominal) supaya skema tetap ada.
  - perkiraan waktu "rathole berlaku sejak" dari data: setelah TD lubang tercapai dan string keluar ke permukaan, saat
    pertama string (casing) sampai di shoe dan diam di sana ≥ 2 jam (casing di-set / cementing)."""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

from . import hydraulics as hy

RATHOLE_MIN_FT = 50.0
SHOE_TOL_FT = 50.0          # sama dengan aturan section: shoe boleh sedikit lebih dalam dari awal lubang berikutnya
# OD casing API standar; OD perkiraan = OD standar terkecil yang lebih besar dari ID (6,276 → 7", 8,921 → 9-5/8")
STD_OD = (4.5, 5.0, 5.5, 7.0, 7.625, 9.625, 10.75, 13.375, 16.0, 18.625, 20.0, 24.0, 30.0)
_FRAC = {0.125: "1/8", 0.25: "1/4", 0.375: "3/8", 0.5: "1/2", 0.625: "5/8", 0.75: "3/4", 0.875: "7/8"}


def fmt_in(x: float | None) -> str:
    """13.375 → 13-3/8\"."""
    if x is None:
        return ""
    w = int(x)
    fr = round(x - w, 3)
    if fr < 0.01:
        return f'{w}"'
    return f'{w}-{_FRAC[fr]}"' if fr in _FRAC else f'{x:g}"'


def _r(x, nd: int = 3):
    return None if x is None else round(float(x), nd)


# ------------------------------------------------------------------ Excel
def _norm(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


def _col(hdr: dict[int, str], *keys: str, exclude: tuple = ()) -> int | None:
    for c, h in hdr.items():
        if any(k in h for k in keys) and not any(e in h for e in exclude):
            return c
    return None


def _table(rows: list[list], hr: int, cols: dict[str, int | None], name_col: int) -> list[dict]:
    out = []
    for r in rows[hr + 1:]:
        nm = r[name_col] if name_col < len(r) else None
        if nm in (None, "") or not str(nm).strip():
            break
        rec = {"name": str(nm).strip()}
        for k, c in cols.items():
            v = r[c] if c is not None and c < len(r) else None
            rec[k] = v.strip() if isinstance(v, str) else v
        out.append(rec)
    return out


def _numf(v):
    if v in (None, ""):
        return None
    if isinstance(v, str):
        v = v.replace(",", "")
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_xlsx(content: bytes) -> dict:
    """Baca laporan WBG (tabel 'Hole Profile' + 'Tubulars'); posisi kolom dicari dari teks header."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"file bukan Excel yang bisa dibaca ({type(e).__name__})")
    holes: list[dict] = []
    casings: list[dict] = []
    meta: dict = {}
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        for i, r in enumerate(rows):
            hdr = {c: _norm(v) for c, v in enumerate(r) if v not in (None, "")}
            for c, h in hdr.items():   # meta "Label:" → sel isi berikutnya
                if h.endswith(":") and c + 1 < len(r):
                    val = next((x for x in r[c + 1:] if x not in (None, "")), None)
                    if val is not None:
                        meta.setdefault(h[:-1].strip(), val if isinstance(val, (int, float)) else str(val).strip())
            if not holes and "section" in hdr.values() and _col(hdr, "diameter") is not None:
                nc = next(c for c, h in hdr.items() if h == "section")
                raw = _table(rows, i, {"diameter": _col(hdr, "diameter"), "start_md": _col(hdr, "start", "top"),
                                       "end_md": _col(hdr, "end", "bottom", "base")}, nc)
                holes = [{"name": x["name"], **{k: _numf(x[k]) for k in ("diameter", "start_md", "end_md")}} for x in raw]
            od_c = next((c for c, h in hdr.items() if h.startswith("od")), None)
            id_c = next((c for c, h in hdr.items() if h.startswith("id")), None)
            if not casings and od_c is not None and id_c is not None:
                nc = _col(hdr, "casing", "string", "tubular", "liner") or min(hdr)
                raw = _table(rows, i, {"od": od_c, "id": id_c, "weight": _col(hdr, "wt", "weight"),
                                       "grade": _col(hdr, "grade"), "top_md": _col(hdr, "start", "top"),
                                       "shoe_md": _col(hdr, "end", "shoe", "setting", "bottom")}, nc)
                casings = [{"name": x["name"], "grade": str(x.get("grade") or "").strip(),
                            **{k: _numf(x[k]) for k in ("od", "id", "weight", "top_md", "shoe_md")}} for x in raw]
    if not holes:
        raise ValueError("tabel Hole Profile tidak ditemukan (header 'Section' + 'Diameter (in)' + 'Start MD' + 'End MD')")
    m = {k: str(v) for k, v in meta.items() if k in ("well name", "wellbore geometry name", "field name", "created by",
                                                      "checked by", "date", "client name")}
    return {"meta": m, "holes": holes, "casings": casings}


# ------------------------------------------------------------------ validasi
def _num(v, name: str, lo: float, hi: float, where: str, required: bool = True) -> float | None:
    if v in (None, ""):
        if required:
            raise ValueError(f"{where}: {name} wajib diisi")
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{where}: {name} harus angka")
    if not lo <= x <= hi:
        raise ValueError(f"{where}: {name} {x:g} di luar rentang {lo:g}–{hi:g}")
    return x


def drilled(geom: dict | None) -> list[dict]:
    return [h for h in (geom or {}).get("holes", []) if h.get("diameter")]


def clean(geom: dict | None) -> tuple[dict | None, list[str]]:
    """(geometri bersih, peringatan). ValueError (bahasa Indonesia) untuk isian yang tidak bisa dipakai."""
    if not geom or not (geom.get("holes") or geom.get("casings")):
        return None, []
    holes, casings, warn = [], [], []
    for i, h in enumerate(geom.get("holes") or []):
        w = f"Hole Profile baris {i + 1}"
        x = {"name": str(h.get("name") or "").strip()[:60],
             "diameter": _num(h.get("diameter"), "diameter", 2, 48, w, required=False),
             "start_md": _num(h.get("start_md"), "start MD", 0, 40000, w),
             "end_md": _num(h.get("end_md"), "end MD", 0, 40000, w)}
        if x["end_md"] <= x["start_md"]:
            raise ValueError(f"{w}: end MD ({x['end_md']:g}) harus lebih dalam dari start MD ({x['start_md']:g})")
        if not x["name"]:
            x["name"] = f'{fmt_in(x["diameter"])} Section' if x["diameter"] else "—"
        holes.append({k: _r(v) if k != "name" else v for k, v in x.items()})
    for i, c in enumerate(geom.get("casings") or []):
        w = f"Tubulars baris {i + 1}"
        x = {"name": str(c.get("name") or "").strip()[:60],
             "od": _num(c.get("od"), "OD", 2, 48, w), "id": _num(c.get("id"), "ID", 1.5, 47, w),
             "weight": _num(c.get("weight"), "linear weight", 1, 500, w, required=False),
             "grade": str(c.get("grade") or "").strip()[:20],
             "top_md": _num(c.get("top_md"), "start MD", 0, 40000, w, required=False) or 0.0,
             "shoe_md": _num(c.get("shoe_md"), "end (shoe) MD", 1, 40000, w)}
        if x["id"] >= x["od"]:
            raise ValueError(f"{w}: ID ({x['id']:g}) harus lebih kecil dari OD ({x['od']:g})")
        if x["shoe_md"] <= x["top_md"]:
            raise ValueError(f"{w}: end (shoe) MD ({x['shoe_md']:g}) harus lebih dalam dari start MD ({x['top_md']:g})")
        if not x["name"]:
            x["name"] = f'{fmt_in(x["od"])} Casing'
        casings.append({k: _r(v) if isinstance(v, float) else v for k, v in x.items()})
    holes.sort(key=lambda h: (h["diameter"] is not None, h["start_md"]))   # air gap / water depth di atas
    casings.sort(key=lambda c: c["shoe_md"])
    dh = [h for h in holes if h["diameter"]]
    if not dh:
        raise ValueError("Hole Profile: minimal satu lubang dengan diameter")
    for a, b in zip(dh, dh[1:]):
        if b["start_md"] > a["end_md"] + 1:
            warn.append(f"Hole Profile: celah {a['end_md']:g}–{b['start_md']:g} ft antara {a['name']} dan {b['name']}")
        elif b["start_md"] < a["end_md"] - 1:
            warn.append(f"Hole Profile: {b['name']} mulai {b['start_md']:g} ft, tumpang tindih dengan {a['name']} (sampai {a['end_md']:g} ft)")
        if b["diameter"] > a["diameter"]:
            warn.append(f"Hole Profile: {b['name']} ({b['diameter']:g}\") lebih besar dari lubang di atasnya ({a['diameter']:g}\")")
    for c in casings:
        h = hole_at(dh, c["shoe_md"])
        if h is None:
            warn.append(f"Tubulars: shoe {c['name']} ({c['shoe_md']:g} ft) tidak berada di lubang mana pun di Hole Profile")
        elif c["od"] > h["diameter"] + 0.01:
            warn.append(f"Tubulars: OD {c['name']} ({c['od']:g}\") lebih besar dari lubang {h['name']} ({h['diameter']:g}\")")
    meta = {str(k)[:40]: str(v)[:120] for k, v in (geom.get("meta") or {}).items() if v not in (None, "")}
    return {"meta": meta, "holes": holes, "casings": casings}, warn


def hole_at(dh: list[dict], md: float) -> dict | None:
    """Lubang (diameter terisi) tempat kedalaman md berada; bila di batas, lubang yang di atasnya."""
    best = None
    for h in dh:
        if h["start_md"] < md <= h["end_md"] + 0.5:
            best = h if best is None or h["start_md"] > best["start_md"] else best
    return best


# ------------------------------------------------------------------ turunan
def ratholes(geom: dict | None, min_ft: float = RATHOLE_MIN_FT) -> list[dict]:
    dh = drilled(geom)
    out = []
    for c in (geom or {}).get("casings", []):
        h = hole_at(dh, c["shoe_md"])
        if h is None:
            continue
        ln = h["end_md"] - c["shoe_md"]
        if ln > 0.5:
            out.append({"casing": c["name"], "od": c["od"], "hole": h["name"], "hole_diameter": h["diameter"],
                        "top_md": c["shoe_md"], "base_md": h["end_md"], "length_ft": round(ln, 1),
                        "significant": ln >= min_ft})
    return out


def case_rathole(geom: dict | None) -> dict | None:
    """Rathole terpanjang yang ≥ RATHOLE_MIN_FT (kandidat zona studi rathole), atau None."""
    sig = [r for r in ratholes(geom) if r["significant"]]
    return max(sig, key=lambda r: r["length_ft"]) if sig else None


def casing_above(geom: dict, md: float) -> dict | None:
    """Casing terdalam yang shoe-nya ≤ md + SHOE_TOL_FT (sudah terpasang saat lubang mulai md dibor)."""
    cs = [c for c in geom.get("casings", []) if c["shoe_md"] <= md + SHOE_TOL_FT]
    return max(cs, key=lambda c: c["shoe_md"]) if cs else None


KEEP = ("preset", "pv", "yp", "pwd_offset_ft", "since", "note")


def to_sections(geom: dict, existing: list[dict] | None) -> list[dict]:
    """Usulan baris section dari WBG; kolom di luar WBG diambil dari baris lama dengan ukuran lubang sama (from_md
    terdekat). Baris lama berlaku-sejak-waktu yang tidak cocok dengan lubang mana pun tetap dipertahankan (logika
    waktu rathole, mis. GW339 5.354)."""
    ex = list(existing or [])
    used: set[int] = set()
    out = []
    for h in drilled(geom):
        c = casing_above(geom, h["start_md"])
        row = {"from_md": h["start_md"], "hole_size": h["diameter"], "shoe_md": c["shoe_md"] if c else None,
               "casing_id": c["id"] if c else None, "preset": None, "pv": None, "yp": None, "pwd_offset_ft": None,
               "since": None, "note": "Wellbore geometry"}
        cand = [(abs(e["from_md"] - h["start_md"]), j) for j, e in enumerate(ex)
                if j not in used and abs(float(e.get("hole_size") or 0) - h["diameter"]) < 0.1]
        if cand:
            j = min(cand)[1]
            used.add(j)
            for k in KEEP:
                if ex[j].get(k) not in (None, ""):
                    row[k] = ex[j][k]
        out.append(row)
    mds = {r["from_md"] for r in out}
    for j, e in enumerate(ex):
        if j not in used and e.get("since") and e["from_md"] not in mds:
            out.append({k: e.get(k) for k in ("from_md", "hole_size", "shoe_md", "casing_id", *KEEP)})
    return sorted(out, key=lambda r: r["from_md"])


def from_sections(sections: list[dict] | None, td_md: float | None) -> dict | None:
    """Geometri perkiraan dari data section (untuk sumur yang belum punya WBG)."""
    rows = sorted(sections or [], key=lambda s: s["from_md"])
    if not rows:
        return None
    holes: list[dict] = []
    for s in rows:
        if holes and abs(holes[-1]["diameter"] - s["hole_size"]) < 0.01:
            continue
        holes.append({"name": f"{fmt_in(s['hole_size'])} Section", "diameter": s["hole_size"], "start_md": s["from_md"]})
    for a, b in zip(holes, holes[1:]):
        a["end_md"] = b["start_md"]
    last = holes[-1]
    last["end_md"] = max(float(td_md or 0), last["start_md"] + 1)
    casings, seen = [], set()
    for s in rows:
        sh = s.get("shoe_md")
        if sh is None or sh in seen:
            continue
        seen.add(sh)
        cid = s.get("casing_id") or hy.casing_id_for(s["hole_size"])
        od = next((o for o in STD_OD if o > cid + 0.2), round(cid + 0.7, 3))
        casings.append({"name": f"{fmt_in(od)} Casing", "od": od, "id": cid, "weight": None, "grade": "",
                        "top_md": 0.0, "shoe_md": sh})
    return {"meta": {}, "holes": holes, "casings": casings}


def estimate_since(df: pd.DataFrame, shoe_md: float, base_md: float, hold_h: float = 2.0) -> pd.Timestamp | None:
    """Perkiraan waktu casing di-set untuk rathole shoe→base. df: index waktu, kolom bit_depth & hole_depth (agregat
    beberapa menit cukup). Urutan: TD lubang tercapai → string keluar ke permukaan → string sampai shoe dan bertahan di
    ±30 ft dari shoe (tidak lebih dalam) selama ≥ hold_h jam. None bila pola tidak ditemukan."""
    if df.empty or "bit_depth" not in df or "hole_depth" not in df:
        return None
    df = df.sort_index()
    td = df.index[df["hole_depth"] >= base_md - 5]
    if not len(td):
        return None
    d = df.loc[td[0]:]
    out = d.index[d["bit_depth"] < min(500.0, 0.2 * shoe_md)]
    if not len(out):
        return None
    d = d.loc[out[0]:]
    bit = d["bit_depth"]
    for t in bit.index[(bit >= shoe_md - 30).to_numpy()]:
        w = bit.loc[t:t + pd.Timedelta(hours=hold_h)]
        if w.index[-1] - t < pd.Timedelta(hours=hold_h) * 0.9:
            return None
        if w.max() <= shoe_md + 30 and w.min() >= shoe_md - 60:
            return t
    return None


def shoes(geometry: dict | None, sections: list[dict] | None, shoe_md: float | None = None) -> list[dict]:
    """Daftar shoe casing untuk label grafik: [{md, od, label: '9-5/8" shoe'}], urut dangkal → dalam.
    Sumber: geometry (WBG) bila ada, selain itu perkiraan dari section; shoe_md sumur ditambahkan bila belum tercakup."""
    geom = geometry if geometry and geometry.get("casings") else from_sections(sections, None)
    out = []
    for c in (geom or {}).get("casings", []):
        if c.get("shoe_md") is None:
            continue
        od = c.get("od")
        out.append({"md": float(c["shoe_md"]), "od": od, "label": f"{fmt_in(od)} shoe" if od else "shoe"})
    if shoe_md is not None and not any(abs(s["md"] - shoe_md) <= SHOE_TOL_FT for s in out):
        out.append({"md": float(shoe_md), "od": None, "label": "shoe"})
    return sorted(out, key=lambda s: s["md"])
