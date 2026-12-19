"""Baca file pipe / BHA tally dan casing tally (Excel .xlsx/.xlsm atau CSV) menjadi usulan tally (core/tally.py).

Format lapangan berbeda-beda, jadi pembacaan berdasarkan judul kolom, bukan posisi:
  * baris judul = baris pertama (dalam 40 baris teratas) yang memuat kolom panjang + (OD atau nomor joint / deskripsi);
  * kolom dikenali dari kata kunci: deskripsi/komponen, OD, ID, berat (lb/ft), panjang, nomor joint; kumulatif diabaikan;
  * satuan panjang meter (judul memuat "(m)") dikonversi ke ft; OD/ID boleh pecahan ("6 1/2", "9-5/8\"").
Jenis tally: casing bila nama file / sheet / judul memuat casing / csg / liner, atau tabel berisi nomor joint tanpa
deskripsi komponen BHA. Urutan disimpan dari bit / shoe ke atas: bila "bit" ada di baris terakhir, urutan dibalik.
Format driller's tally (Greatwall / PHR "Drillers Running Tally"): OD / ID / berat tidak per baris tetapi di tabel
"Pipe Data Section" (Item DP / HWDP / DC / XO / Casing Joints, Size OD-ID, Weight) dan tabel OD-ID BHA di kanan; tiap
komponen dicocokkan lewat nama atau jenisnya (HWDP, DP, collar, X-over, float shoe, …) dan ukuran di deskripsinya
(mis. 6-3/4" PM Collar). ID yang tidak tertulis diperkirakan dan diberi peringatan. Kolom informasi kumulatif (Weight
Indicator, Top Depth, Capacity, …) diabaikan. Lembar yang menyebut nama sumur lain diberi tanda dan ditaruh di akhir.
Hasil adalah usulan untuk ditinjau di editor tally (belum disimpan).
"""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

M2FT = 3.28084
# kolom informasi / kumulatif yang tidak dibaca (mis. "Weight In-dicator", "Weigth In Air", "Top Depth")
SKIP = re.compile(r"indicator|in\s*air|in\s*mud|\(\s*lbs?\s*\)|weigth\s*in|weight\s*in|hook\s*load|top\s*depth|stand\s*down|^\s*run\s*#|^\s*std\.?\s*#"
                  r"|capacity|displ|ann\.?\s*vol|inclination|serial|^\s*s/?n\s*$|rotating|^\s*bf\s*$|^\s*grade", re.I)
KEYS = {   # urutan penting: kolom kumulatif dikenali dulu supaya tidak terbaca sebagai panjang
    "cum": re.compile(r"cum|kumulatif|total\s*(length|depth|panjang)|running\s*total|\bdepth\b|kedalaman|setting", re.I),
    "joint": re.compile(r"^\s*(jt|jts|jnt|joint|sambungan|no|#|nomor|item\s*no)\.?\s*(#|no\.?|number|nr\.?)?\s*$", re.I),
    "name": re.compile(r"desc|component|komponen|item|equipment|tool|nama|type", re.I),
    "od": re.compile(r"\bo\.?\s?d\b|outer|outside|max\s*od|body\s*od", re.I),
    "id": re.compile(r"\bi\.?\s?d\b|inner|inside|bore", re.I),
    "ppf": re.compile(r"weight|weigth|lb\s*/\s*ft|ppf|berat|\bwt\b|#/ft", re.I),
    "length": re.compile(r"length|panjang|\blen\b|lgth|\blength\b", re.I),
}
CASING_WORD = re.compile(r"casing|csg|liner", re.I)
NOT_CASING = re.compile(r"casing\s*id|last\s*(float\s*)?shoe|csg\s*id", re.I)   # isian kepala tally BHA, bukan casing tally
# jenis komponen untuk mencocokkan baris dengan tabel Pipe Data (urutan penting)
TYPES = (("hwdp", re.compile(r"hwdp|heavy\s*weight", re.I)), ("bitsub", re.compile(r"bit\s*sub", re.I)),
         ("floatshoe", re.compile(r"float\s*shoe|guide\s*shoe|\bshoe\b", re.I)), ("floatcollar", re.compile(r"float\s*collar|landing\s*collar", re.I)),
         ("casing", re.compile(r"casing|csg", re.I)), ("dp", re.compile(r"\bdp\b|drill\s*pipe", re.I)),
         ("xo", re.compile(r"x-?\s*over|cross\s*over|\bxo\b", re.I)), ("dc", re.compile(r"\bdc\b|drill\s*collar|nmdc|\bcollar\b", re.I)))
UNI_FRAC = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
SIZE_RX = r"(\d{1,2}(?:\.\d+)?)(?:\s*[- ]\s*(\d{1,2})\s*/\s*(\d{1,2}))?\s*(?:\"|''|'|”|in\b|inch)"
WELL_LABEL = re.compile(r"^\s*(common\s*well\s*name|legal\s*well\s*name|well\s*name|nama\s*sumur|well\s*no\.?)\s*:?\s*$", re.I)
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
# ID nominal API bila tally tidak menulis ID: OD (in) -> ID (in), berat umum (DP 5" 19,5 · 4-1/2" 16,6 · 3-1/2" 13,3 lb/ft)
DP_ID = {5.5: 4.778, 5.0: 4.276, 4.5: 3.826, 4.0: 3.340, 3.5: 2.764, 2.875: 2.151}
HWDP_ID = {5.0: 3.0, 4.5: 2.75, 4.0: 2.5625, 3.5: 2.0625}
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


def pipe_id(kind: str | None, od: float | None) -> float | None:
    """ID nominal drill pipe / HWDP untuk OD terdekat (±0,2 in: OD DP lapangan bisa terukur 4,855 untuk 5")."""
    tab = {"dp": DP_ID, "hwdp": HWDP_ID}.get(kind or "")
    if not tab or not od:
        return None
    k = min(tab, key=lambda x: abs(x - od))
    return tab[k] if abs(k - od) <= 0.2 else None


def uncumulate_ppf(comps: list[dict]) -> bool:
    """Kolom berat yang ternyata KUMULATIF (klb atau lb) → lb/ft per komponen. True bila dikoreksi.

    BEKA 00257 (BHAReport): 0,30 → 145,56 naik terus; selisih / panjang = 49,3 (HWDP) dan 19,5 (DP) lb/ft persis."""
    w = [c.get("ppf") for c in comps]
    ln = [c.get("length") for c in comps]
    if len(comps) < 6 or any(x is None for x in w) or any(not x for x in ln):
        return False
    d = np.diff(w)
    if (d > 0).all():
        step = np.r_[w[0], d]
    elif (d < 0).all():
        step = np.r_[-d, w[-1]]
    else:
        return False
    per = step / np.array(ln, dtype=float)
    k = next((f for f in (1000.0, 1.0) if 10 <= float(np.median(per * f)) <= 300), None)
    # tabel berat per ft yang kebetulan berurutan (mis. 2 ukuran pipa) tidak naik di setiap baris sampai ≥ 10×
    if k is None or max(w) < 10 * min(w) or (per * k > 1000).any():
        return False
    for c, v in zip(comps, per * k):
        c["ppf"] = round(float(v), 2)
    return True


def _uni(s: str) -> str:
    for k, v in UNI_FRAC.items():
        s = re.sub(rf"\s*-?\s*{k}", f"-{v}", s)
    return s


def size_in(desc: str, lead: bool = True) -> float | None:
    """Ukuran di deskripsi: '6-3/4" PM Collar' -> 6.75, '8-½" PDC Bit' -> 8.5; lead=False: ukuran pertama di mana saja."""
    s = _uni(str(desc or ""))
    m = re.match(r"^\s*" + SIZE_RX, s, re.I) if lead else re.search(SIZE_RX, s, re.I)
    if not m:
        return None
    x = float(m.group(1)) + (float(m.group(2)) / float(m.group(3)) if m.group(2) else 0.0)
    return x if 1 <= x <= 40 else None


def kind_of(name: str) -> str | None:
    for k, rx in TYPES:
        if rx.search(name or ""):
            return k
    return None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9/]", "", _uni(str(s)).lower())


def _cell(v) -> str:
    s = "" if v is None else str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def _lookups(df: pd.DataFrame, upto: int) -> list[dict]:
    """Tabel OD / ID / berat di kepala lembar: 'Pipe Data Section' (Item, Size/OD, ID, Weight) dan tabel OD-ID BHA."""
    out: list[dict] = []
    seen = set()
    for r in range(min(upto, len(df))):
        row = [_cell(x) for x in df.iloc[r].tolist()]
        for c, txt in enumerate(row):
            if not re.match(r"^(od|size)\b", txt, re.I):
                continue
            idc = next((k for k in range(c + 1, min(c + 4, len(row))) if re.match(r"^id\b", row[k], re.I)), None)
            sub = [_cell(x) for x in df.iloc[r + 1].tolist()] if r + 1 < upto else []
            if idc is None and sub and re.match(r"^od\b", sub[c] if c < len(sub) else "", re.I):
                idc = next((k for k in range(c + 1, min(c + 4, len(sub))) if re.match(r"^id\b", sub[k], re.I)), None)
            wc = next((k for rr in (row, sub) for k in range(c + 1, len(rr)) if re.search(r"weight|lb\s*/\s*ft", rr[k], re.I)), None)
            for rr in range(r + 1, min(upto, r + 16)):
                vals = [_cell(x) for x in df.iloc[rr].tolist()]
                od = num(vals[c]) if c < len(vals) else None
                if od is None or not 1 <= od <= 40:
                    continue
                idd = num(vals[idc]) if idc is not None and idc < len(vals) else None
                if idd is not None and not 0.5 <= idd < od:
                    idd = None
                name = next((vals[k] for k in range(c - 1, -1, -1) if vals[k] and num(vals[k]) is None and vals[k] != ":"
                             and not re.fullmatch(r"[A-Z]-?\d{2,3}|\(.*\)", vals[k])), "")
                if not name:
                    continue
                ppf = None
                if wc is not None:
                    ppf = next((v for v in (num(vals[k]) for k in range(wc, min(wc + 3, len(vals)))) if v is not None and 3 <= v <= 400), None)
                key = (_norm(name), od, idd)
                if key not in seen:
                    seen.add(key)
                    out.append({"name": name, "norm": _norm(name), "kind": kind_of(name), "od": od, "id": idd, "ppf": ppf})
    return out


def _match(nm: str, od: float | None, look: list[dict]) -> tuple[dict | None, bool]:
    """(baris tabel, cocok lewat nama?) untuk satu komponen."""
    n = _norm(nm)
    named = [x for x in look if len(x["norm"]) >= 5 and (x["norm"] in n or n in x["norm"])]
    if named:
        return max(named, key=lambda x: len(x["norm"])), True
    k = kind_of(nm)
    same = [x for x in look if k and x["kind"] == k]
    if same:
        return min(same, key=lambda x: abs((x["od"] or 0) - (od or x["od"] or 0))), False
    return None, False


def _well_names(df: pd.DataFrame, upto: int) -> list[str]:
    names = []
    for r in range(min(upto, len(df))):
        row = [_cell(x) for x in df.iloc[r].tolist()]
        for c, txt in enumerate(row):
            if WELL_LABEL.match(txt) or re.match(r"^\s*(common\s*well\s*name|legal\s*well\s*name|well\s*name)\s*:\s*\S", txt, re.I):
                inline = re.sub(r"^.*?:\s*", "", txt) if ":" in txt and not WELL_LABEL.match(txt) else ""
                val = inline or next((v for v in row[c + 1:c + 14] if v and v != ":"), "")
                if val:
                    names.append(val)
    return names


def _subseq(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def _well_key(s: str) -> tuple[list[str], set[int]]:
    return re.findall(r"[a-z]+", s.lower()), {int(x) for x in re.findall(r"\d+", s)}


def same_well(sheet_names: list[str], well: str) -> bool | None:
    """None = lembar tidak menyebut nama sumur; True bila salah satu nama cocok (mis. 'SIKLADI 00038' ~ 'SIKL 038')."""
    if not sheet_names or not well:
        return None
    wl, wn = _well_key(well)
    for s in sheet_names:
        sl, sn = _well_key(s)
        if _norm(s) == _norm(well):
            return True
        if wl and wn and any(t.startswith(wl[0]) or wl[0].startswith(t) for t in sl if len(t) >= 3) and wn & sn:
            return True
        # singkatan rig: 'KTB583' ~ 'KOTABATAK 00583' (huruf berurutan, huruf pertama sama, nomor sama)
        if wl and wn and any(len(t) >= 3 and t[0] == wl[0][0] and _subseq(t, wl[0]) for t in sl) and wn & sn:
            return True
    return False


def _header(df: pd.DataFrame) -> tuple[int, dict, bool] | None:
    """(indeks baris judul, {kunci: kolom}, panjang dalam meter?)."""
    for r in range(min(len(df), 40)):
        cells = [str(x).strip() for x in df.iloc[r].tolist()]
        # judul dua baris (mis. "Length" lalu "(ft)") → gabungkan dengan baris berikutnya untuk satuan
        nxt = [str(x).strip() for x in df.iloc[r + 1].tolist()] if r + 1 < len(df) else [""] * len(cells)
        found: dict[str, int] = {}
        for c, txt in enumerate(cells):
            sub = nxt[c] if c < len(nxt) and nxt[c].lower() != "nan" else ""
            if not txt or txt.lower() == "nan" or len(txt) > 60 or SKIP.search(txt) or SKIP.search(f"{txt} {sub}"):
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


def _unstack(df: pd.DataFrame, r0: int, col: dict) -> pd.DataFrame:
    """Tally casing rig (klien 19 Des, KTB583): tabel dipecah jadi beberapa blok berdampingan
    'NO | CT | LENGTH | COLLAR | ACCLTV' ×3 → blok disusun ke bawah, kolom kunci tiap blok dipetakan ke kolom blok pertama."""
    if "joint" not in col or "length" not in col:
        return df
    hdr = [_cell(x) for x in df.iloc[r0].tolist()]
    js = [c for c, t in enumerate(hdr) if t and KEYS["joint"].match(t)]
    starts = [j for k, j in enumerate(js) if any(KEYS["length"].search(hdr[c] or "") for c in range(j + 1, js[k + 1] if k + 1 < len(js) else len(hdr)))]
    if len(starts) < 2 or starts[0] != col["joint"]:
        return df
    w = starts[1] - starts[0]
    body = df.iloc[r0 + 1:]
    # tabel berakhir di baris ringkasan ('2 EA CT', 'NOTE :', 'TOTAL'): catatan di bawahnya (no. casing tidak dipakai, dll.) bukan joint
    end_rx = re.compile(r"\bea\s+ct\b|^\s*note\b|^\s*total\b", re.I)
    cut = next((i for i, (_, r) in enumerate(body.iterrows()) if any(end_rx.search(_cell(x)) for x in r.tolist()[:starts[-1] + 1])), None)
    if cut is not None:
        body = body.iloc[:cut]
    rows = []
    for k, j in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else min(len(hdr), j + w)
        pos = {}
        for key, c0 in col.items():
            hit = next((c for c in range(j, end) if hdr[c] and KEYS[key].search(hdr[c]) and not SKIP.search(hdr[c])), None)
            pos[key] = hit if hit is not None else (j + c0 - starts[0] if j + c0 - starts[0] < end else None)
        for _, r in body.iterrows():
            new = [np.nan] * df.shape[1]
            for key, c0 in col.items():
                if pos[key] is not None:
                    new[c0] = r.iloc[pos[key]]
            rows.append(new)
    head = df.iloc[:r0 + 1].copy()
    return pd.concat([head, pd.DataFrame(rows, columns=df.columns)], ignore_index=True)


def _top_text(df: pd.DataFrame, upto: int) -> str:
    vals = df.iloc[:upto].astype(str).to_numpy().ravel().tolist()
    return " ".join(v for v in vals if v and v.lower() != "nan")


def _sheet(df: pd.DataFrame, label: str, fname: str, well: str = "") -> dict | None:
    df = df.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    df.columns = range(df.shape[1])
    h = _header(df)
    if not h:
        return None
    r0, col, metric = h
    df = _unstack(df, r0, col)
    top = _top_text(df, r0)
    body = df.iloc[r0 + 1:]
    jt_col_is_joint = "joint" in col and bool(re.match(r"^\s*(jt|jts|jnt|joint)", _cell(df.iloc[r0, col["joint"]]), re.I))
    warn: list[str] = []
    look = _lookups(df, r0)
    is_casing = bool(CASING_WORD.search(label) or CASING_WORD.search(fname) or CASING_WORD.search(NOT_CASING.sub(" ", top)))
    # OD / berat / grade casing sering hanya ditulis di kepala lembar, mis. 'Casing 7" 26 ppf L-80'
    head_od = head_ppf = None
    m = re.search(r"(\d{1,2}(?:\.\d+)?(?:[ -]\d/\d)?)\s*(?:\"|in\b|inch)", top, re.I)
    if m:
        head_od = inch(m.group(1))
    m = re.search(r"(\d{2,3}(?:\.\d+)?)\s*(?:ppf|lb/ft|#/ft|lbs?/ft|#)", top, re.I)
    if m:
        head_ppf = float(m.group(1))
    # ID casing tertulis di kepala lembar, mis. 'Csg ID 6.306 Inch' (tally casing rig)
    head_id = None
    for r in range(min(r0, len(df))):
        cells = [_cell(x) for x in df.iloc[r].tolist()]
        for c, txt in enumerate(cells):
            if re.match(r"^\s*(csg|casing)\s*i\.?d\.?\s*:?\s*$", txt, re.I):
                head_id = next((num(v) for v in cells[c + 1:c + 4] if num(v)), None)
    grade = re.search(r"\b([JKLNPQ]-?\d{2,3}|P-?110|C-?\d{2,3}|T-?95)\b", top)
    comps = []
    for _, row in body.iterrows():
        g = lambda k: row[col[k]] if k in col and col[k] in row.index else None  # noqa: E731
        if re.search(r"\b(total|remaining|prepared\s*by|jumlah|grand)\b|\bea\s+ct\b|^\s*note\b", " ".join(_cell(x) for x in row.tolist()[:8]), re.I):
            continue                                    # baris ringkasan di bawah tabel (Total Run Casing, Remaining, …)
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
        elif jt_col_is_joint and jt_s and num(jt_s) is not None and not re.search(r"\d\s*$", nm) and kind_of(nm) in ("hwdp", "dp", "casing", "dc"):
            nm = f"{nm} #{jt_s}"                        # 'Casing Joint' + Jnt # 12 -> 'Casing Joint #12'
        nm = re.sub(r"\s+", " ", nm)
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
    if uncumulate_ppf(comps):
        warn.append("kolom berat berisi berat kumulatif: diubah menjadi lb/ft per komponen")
    # isi OD / ID / berat yang kosong: deskripsi, tabel Pipe Data / OD-ID di kepala lembar, kepala casing
    guess: list[str] = []
    for c in comps:
        lead = size_in(c["name"])
        m, by_name = _match(c["name"], c["od"] or lead, look)
        if c["od"] is None:
            c["od"] = lead or (m["od"] if m else None) or (size_in(c["name"], lead=False) if not is_casing else None)
        if m and c["id"] is None and m["id"] and (by_name or abs(m["od"] - (c["od"] or m["od"])) <= 0.75) and m["id"] < (c["od"] or 99):
            c["id"] = m["id"]
        if m and c["ppf"] is None and m["ppf"] and (by_name or abs(m["od"] - (c["od"] or m["od"])) <= 0.75):
            c["ppf"] = m["ppf"]
        if c["ppf"] is None and is_casing:
            w = re.search(r"(\d{2,3}(?:\.\d+)?)\s*(?:#|ppf|lb/ft)", c["name"], re.I)
            c["ppf"] = float(w.group(1)) if w else None
    if is_casing:
        joints = [c for c in comps if kind_of(c["name"]) == "casing" or re.match(r"^joint", c["name"], re.I)]
        j_od = max((c["od"] for c in joints if c["od"]), key=[c["od"] for c in joints].count, default=None)
        cj = next((x for x in look if x["kind"] == "casing" and x["ppf"]), None)
        j_ppf = max((c["ppf"] for c in joints if c["ppf"]), key=[c["ppf"] for c in joints].count, default=None) or (cj["ppf"] if cj else None)
    for c in comps:
        if c["od"] is None and head_od and is_casing:
            c["od"] = head_od
        if c["od"] is None and is_casing:
            c["od"] = j_od
        if c["ppf"] is None and is_casing:
            c["ppf"] = head_ppf or j_ppf
        if c["id"] is None and is_casing and head_id and c["od"] and 0.6 * c["od"] < head_id < c["od"]:
            c["id"] = head_id
        if c["id"] is None and is_casing:
            c["id"] = casing_id(c["od"], c["ppf"]) or casing_id(c["od"], j_ppf)
        if c["id"] is None and c["od"] and not is_casing:
            # tidak tertulis: ID dari baris tabel dengan OD terdekat (±0,75 in), selain itu ID collar / pipa umum
            near = min((x for x in look if x["id"] and x["id"] < c["od"]), key=lambda x: abs(x["od"] - c["od"]), default=None)
            c["id"] = pipe_id(kind_of(c["name"]), c["od"]) or (near["id"] if near and abs(near["od"] - c["od"]) <= 0.75 else (2.8125 if c["od"] >= 6 else 2.25 if c["od"] >= 4.5 else round(c["od"] * 0.55, 3)))
            guess.append(c["name"])
    if is_casing and head_id:
        api = casing_id(head_od or j_od, head_ppf or j_ppf)
        if api and abs(api - head_id) > 0.02:
            warn.append(f"ID casing di kepala lembar {head_id:g}\" berbeda dari ID API {api:g}\" untuk {head_ppf or j_ppf:g} ppf: dipakai {head_id:g}\", periksa")
    if guess:
        uniq = list(dict.fromkeys(guess))
        warn.append(f"ID {len(guess)} komponen diperkirakan (tidak tertulis di tally): " + ", ".join(uniq[:6]) + (" …" if len(uniq) > 6 else "") + " — periksa")
    miss = sum(c["od"] is None or c["id"] is None for c in comps)
    if miss:
        warn.append(f"{miss} baris tanpa OD / ID: lengkapi sebelum disimpan")
    total = sum(c["length"] or 0 for c in comps)
    ods = [c["od"] for c in comps if c["od"]]
    name = (f"Casing {_fmt_in(max(ods, key=ods.count)) if ods else ''}".strip() if is_casing else (label if label and not label.lower().startswith("sheet") else "BHA"))
    if is_casing and label and not label.lower().startswith("sheet") and not CASING_WORD.fullmatch(label.strip()):
        name = f"{name} · {label}"
    note = f"file {fname}" + (f" · sheet {label}" if label else "") + (f" · {grade.group(1)}" if is_casing and grade else "")
    since = None
    dm = re.search(r"(?:run\s*date|date\s*run|date)\s*:?\s*(20\d\d-\d\d-\d\d)", top, re.I) or re.search(r"\b(20\d\d-\d\d-\d\d)[ T]00:00:00", top)
    if dm:
        since = f"{dm.group(1)}T00:00:00"
    wells = _well_names(df, r0)
    sw = same_well(wells, well)
    if sw is False:
        warn.insert(0, f"lembar ini untuk sumur {wells[0]}, bukan {well}: periksa sebelum disimpan")
    if metric:
        warn.append("panjang dalam meter dikonversi ke ft")
    return {"name": name[:64], "kind": "casing" if is_casing else "drill", "since": since, "note": note[:200], "components": comps[:400],
            "summary": {"n": len(comps), "length_ft": round(total, 1), "od": _fmt_in(max(ods, key=ods.count)) if ods else None},
            "warnings": warn, "other_well": sw is False, "this_well": sw is True}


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


def parse_file(content: bytes, filename: str, well: str = "") -> list[dict]:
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
        try:
            sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None, dtype=object, engine="xlrd")
        except Exception:  # noqa: BLE001
            raise ValueError("file bukan Excel .xls yang valid") from None
    else:
        raise ValueError("format file tally: .xlsx, .xlsm, .xls, atau .csv")
    out = []
    for label, df in sheets.items():
        t = _sheet(df, str(label), filename, well)
        if t:
            out.append(t)
    if any(t["this_well"] for t in out):          # ada lembar sumur ini: lembar sumur lain / tanpa nama sumur tidak diusulkan
        out = [t for t in out if t["this_well"]]
    out.sort(key=lambda t: t["other_well"])
    for t in out:
        t.pop("this_well", None)
    if not out:
        raise ValueError("tabel tally tidak ditemukan: butuh baris judul dengan kolom panjang (Length) dan OD / Joint / Deskripsi")
    names: dict[str, int] = {}
    for t in out:      # nama unik
        n = names.get(t["name"], 0)
        names[t["name"]] = n + 1
        if n:
            t["name"] = f"{t['name']} ({n + 1})"
    return out
