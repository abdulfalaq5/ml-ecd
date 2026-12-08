"""Baca file pipe / BHA tally dan casing tally (Excel .xlsx/.xlsm atau CSV) menjadi usulan tally (core/tally.py).

Format lapangan berbeda-beda, jadi pembacaan berdasarkan judul kolom, bukan posisi:
  * baris judul = baris pertama (dalam 40 baris teratas) yang memuat kolom panjang + (OD atau nomor joint / deskripsi);
  * kolom dikenali dari kata kunci: deskripsi/komponen, OD, ID, berat (lb/ft), panjang, nomor joint; kumulatif diabaikan;
  * satuan panjang meter (judul memuat "(m)") dikonversi ke ft; OD/ID boleh pecahan ("6 1/2", "9-5/8\"").
Jenis tally: casing bila nama file / sheet / judul memuat casing / csg / liner, atau tabel berisi nomor joint tanpa
deskripsi komponen BHA. Urutan disimpan dari bit / shoe ke atas: bila "bit" ada di baris terakhir, urutan dibalik.
Hasil adalah usulan untuk ditinjau di editor tally (belum disimpan).
"""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

M2FT = 3.28084
KEYS = {   # urutan penting: kolom kumulatif dikenali dulu supaya tidak terbaca sebagai panjang
    "cum": re.compile(r"cum|kumulatif|total\s*(length|depth|panjang)|running\s*total|\bdepth\b|kedalaman|setting", re.I),
    "joint": re.compile(r"^\s*(jt|jts|joint|sambungan|no\.?|#|nomor|item\s*no)\b", re.I),
    "name": re.compile(r"desc|component|komponen|item|equipment|tool|nama|type", re.I),
    "od": re.compile(r"\bo\.?\s?d\b|outer|outside|max\s*od|body\s*od", re.I),
    "id": re.compile(r"\bi\.?\s?d\b|inner|inside|bore", re.I),
    "ppf": re.compile(r"weight|lb\s*/\s*ft|ppf|berat|\bwt\b|#/ft", re.I),
    "length": re.compile(r"length|panjang|\blen\b|lgth|\blength\b", re.I),
}
CASING_WORD = re.compile(r"casing|csg|liner", re.I)
BIT_WORD = re.compile(r"\bbit\b|pdc|tricone|rock\s*bit", re.I)
SHOE_WORD = re.compile(r"shoe", re.I)
PIPE_TOP = re.compile(r"\b(dp|drill\s*pipe|hwdp)\b", re.I)
# ID casing API umum: (OD, ppf) -> ID (in)
CASING_ID = {
    (4.5, 11.6): 4.000, (4.5, 13.5): 3.920, (5.5, 15.5): 4.950, (5.5, 17.0): 4.892, (5.5, 20.0): 4.778,
    (7.0, 20.0): 6.456, (7.0, 23.0): 6.366, (7.0, 26.0): 6.276, (7.0, 29.0): 6.184, (7.0, 32.0): 6.094,
    (9.625, 36.0): 8.921, (9.625, 40.0): 8.835, (9.625, 43.5): 8.755, (9.625, 47.0): 8.681,
    (13.375, 54.5): 12.615, (13.375, 61.0): 12.515, (13.375, 68.0): 12.415, (13.375, 72.0): 12.347,
    (20.0, 94.0): 19.124, (20.0, 133.0): 18.730,
}
_FRAC = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:[ -]\s*(\d+)\s*/\s*(\d+))?\s*(?:\"|in|inch|'')?\s*$", re.I)


def inch(v) -> float | None:
    """'6 1/2', '9-5/8"', '6.5', 6.5 -> float; selain itu None."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".")
    m = _FRAC.match(s)
    if not m:
        m2 = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", s)
        return float(m2.group(1)) / float(m2.group(2)) if m2 else None
    x = float(m.group(1))
    if m.group(2):
        x += float(m.group(2)) / float(m.group(3))
    return x


def num(v) -> float | None:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def casing_id(od: float | None, ppf: float | None) -> float | None:
    if not od or not ppf:
        return None
    k = min(CASING_ID, key=lambda x: abs(x[0] - od) * 10 + abs(x[1] - ppf))
    return CASING_ID[k] if abs(k[0] - od) < 0.05 and abs(k[1] - ppf) < 0.6 else None


def _header(df: pd.DataFrame) -> tuple[int, dict, bool] | None:
    """(indeks baris judul, {kunci: kolom}, panjang dalam meter?)."""
    for r in range(min(len(df), 40)):
        cells = [str(x).strip() for x in df.iloc[r].tolist()]
        # judul dua baris (mis. "Length" lalu "(ft)") → gabungkan dengan baris berikutnya untuk satuan
        nxt = [str(x).strip() for x in df.iloc[r + 1].tolist()] if r + 1 < len(df) else [""] * len(cells)
        found: dict[str, int] = {}
        for c, txt in enumerate(cells):
            if not txt or txt.lower() == "nan" or len(txt) > 60:
                continue
            for k, rx in KEYS.items():
                if k not in found and rx.search(txt):
                    found[k] = c
                    break
        if "length" in found and ({"od", "joint", "name"} & set(found)) and len(found) >= 2:
            lc = found["length"]
            unit = (cells[lc] + " " + (nxt[lc] if nxt[lc].lower() != "nan" else "")).lower()
            metric = bool(re.search(r"\(\s*m\s*\)|\bm\b|meter|mtr", unit)) and "ft" not in unit
            return r, found, metric
    return None


def _top_text(df: pd.DataFrame, upto: int) -> str:
    vals = df.iloc[:upto].astype(str).to_numpy().ravel().tolist()
    return " ".join(v for v in vals if v and v.lower() != "nan")


def _sheet(df: pd.DataFrame, label: str, fname: str) -> dict | None:
    df = df.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    df.columns = range(df.shape[1])
    h = _header(df)
    if not h:
        return None
    r0, col, metric = h
    top = _top_text(df, r0)
    body = df.iloc[r0 + 1:]
    warn: list[str] = []
    is_casing = bool(CASING_WORD.search(label) or CASING_WORD.search(fname) or CASING_WORD.search(top))
    # OD / berat / grade casing sering hanya ditulis di kepala lembar, mis. 'Casing 7" 26 ppf L-80'
    head_od = head_ppf = None
    m = re.search(r"(\d{1,2}(?:\.\d+)?(?:[ -]\d/\d)?)\s*(?:\"|in\b|inch)", top, re.I)
    if m:
        head_od = inch(m.group(1))
    m = re.search(r"(\d{2,3}(?:\.\d+)?)\s*(?:ppf|lb/ft|#/ft|lbs?/ft|#)", top, re.I)
    if m:
        head_ppf = float(m.group(1))
    grade = re.search(r"\b([JKLNPQ]-?\d{2,3}|P-?110|C-?\d{2,3}|T-?95)\b", top)
    comps = []
    for _, row in body.iterrows():
        g = lambda k: row[col[k]] if k in col and col[k] in row.index else None  # noqa: E731
        ln = num(g("length"))
        nm = str(g("name") or "").strip()
        if nm.lower() in ("nan", "none"):
            nm = ""
        if ln is None and nm and PIPE_TOP.search(nm) and inch(g("od")):
            pass        # drill pipe teratas tanpa panjang = sampai permukaan
        elif ln is None or ln <= 0 or ln > 40000:
            continue
        elif metric:
            ln *= M2FT
        if re.search(r"^\s*(total|jumlah|sum|grand)", nm, re.I):
            continue
        jt = g("joint")
        jt_s = "" if jt is None or str(jt).lower() == "nan" else str(jt).strip()
        if re.search(r"^\s*(total|jumlah)", jt_s, re.I):
            continue
        od, idd, ppf = inch(g("od")), inch(g("id")), num(g("ppf"))
        if not nm and jt_s and num(jt_s) is None:
            nm = jt_s                                   # mis. "Float shoe" di kolom nomor joint
        if not nm:
            nm = (f"Joint {jt_s}" if jt_s else f"Joint {len(comps) + 1}") if (is_casing or "joint" in col) else f"Komponen {len(comps) + 1}"
        comps.append({"name": nm[:80], "od": od, "id": idd, "ppf": ppf, "length": None if ln is None else round(ln, 2)})
    if not comps:
        return None
    if not is_casing and "name" not in col and "joint" in col:
        is_casing = True
    if not is_casing and sum(bool(CASING_WORD.search(c["name"])) for c in comps) > len(comps) / 2:
        is_casing = True
    # urutan: dari bit / shoe ke atas
    first, last = comps[0]["name"], comps[-1]["name"]
    marker = SHOE_WORD if is_casing else BIT_WORD
    if marker.search(last) and not marker.search(first):
        comps.reverse()
        warn.append("urutan dibalik: " + ("shoe" if is_casing else "bit") + " ada di baris terakhir")
    elif not marker.search(first) and not is_casing:
        warn.append("baris pertama bukan bit: dianggap sudah urut dari bit ke atas, periksa")
    # baris tanpa panjang hanya boleh di paling atas (sampai permukaan)
    comps = [c for i, c in enumerate(comps) if c["length"] is not None or i == len(comps) - 1]
    if not any(c["length"] for c in comps):
        return None
    # isi OD / ID / berat yang kosong
    for c in comps:
        if c["od"] is None and head_od and is_casing:
            c["od"] = head_od
        if c["ppf"] is None and head_ppf and is_casing:
            c["ppf"] = head_ppf
        if c["id"] is None and is_casing:
            c["id"] = casing_id(c["od"], c["ppf"])
    miss = sum(c["od"] is None or c["id"] is None for c in comps)
    if miss:
        warn.append(f"{miss} baris tanpa OD / ID: lengkapi sebelum disimpan")
    total = sum(c["length"] or 0 for c in comps)
    ods = [c["od"] for c in comps if c["od"]]
    name = (f"Casing {_fmt_in(max(ods, key=ods.count)) if ods else ''}".strip() if is_casing else (label if label and not label.lower().startswith("sheet") else "BHA"))
    note = f"file {fname}" + (f" · sheet {label}" if label else "") + (f" · {grade.group(1)}" if is_casing and grade else "")
    if metric:
        warn.append("panjang dalam meter dikonversi ke ft")
    return {"name": name[:64], "kind": "casing" if is_casing else "drill", "since": None, "note": note[:200], "components": comps[:400],
            "summary": {"n": len(comps), "length_ft": round(total, 1), "od": _fmt_in(max(ods, key=ods.count)) if ods else None},
            "warnings": warn}


def _fmt_in(x: float | None) -> str:
    if not x:
        return ""
    w, fr = int(x), x - int(x)
    for den in (2, 4, 8, 16):
        k = round(fr * den)
        if abs(fr * den - k) < 0.02:
            if k == 0:
                return f'{w}"'
            if k == den:
                return f'{w + 1}"'
            from math import gcd
            g = gcd(k, den)
            return f'{w}-{k // g}/{den // g}"'
    return f'{x:g}"'


def parse_file(content: bytes, filename: str) -> list[dict]:
    fn = filename.lower()
    if fn.endswith((".xlsx", ".xlsm")):
        try:
            sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None, dtype=object, engine="openpyxl")
        except Exception:  # noqa: BLE001
            raise ValueError("file bukan Excel .xlsx yang valid") from None
    elif fn.endswith((".csv", ".txt")):
        txt = content.decode("utf-8-sig", errors="replace")
        sep = ";" if txt.count(";") > txt.count(",") else ("\t" if txt.count("\t") > txt.count(",") else ",")
        sheets = {"": pd.read_csv(io.StringIO(txt), header=None, dtype=object, sep=sep, engine="python", on_bad_lines="skip")}
    elif fn.endswith(".xls"):
        raise ValueError("format .xls lama belum didukung: simpan ulang sebagai .xlsx")
    else:
        raise ValueError("format file tally: .xlsx, .xlsm, atau .csv")
    out = []
    for label, df in sheets.items():
        t = _sheet(df, str(label), filename)
        if t:
            out.append(t)
    if not out:
        raise ValueError("tabel tally tidak ditemukan: butuh baris judul dengan kolom panjang (Length) dan OD / Joint / Deskripsi")
    names: dict[str, int] = {}
    for t in out:      # nama unik
        n = names.get(t["name"], 0)
        names[t["name"]] = n + 1
        if n:
            t["name"] = f"{t['name']} ({n + 1})"
    return out
