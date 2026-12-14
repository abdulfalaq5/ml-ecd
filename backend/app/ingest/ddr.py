"""DDR (Drilling Activity Report) PDF → usulan event untuk direview (klien b).

Yang dibaca hanya tabel Time Log (Start, End, Dur, Activity, Depth End, Com). Setiap butir catatan yang menyebut gejala
lubang (loss, overpull, pack-off, stuck, kick) menjadi satu usulan event; kalimat aslinya disimpan sebagai bukti.
Tidak ada yang otomatis dianggap label: semuanya masuk Riwayat Event berstatus Draft.
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timedelta

CLOCK = re.compile(r"^\d{1,2}:\d{2}$")
DUR = re.compile(r"^(\d{1,2}\.\d{2})\b")
NEG = re.compile(r"\b(no|nil|without|w/o|avoid|prevent|zero|not)\b[^.,;]{0,40}$", re.I)
LOSS = r"(?:(?:partial|total|static|dynamic|mud|circulation)\s+loss(?:es)?|loss(?:es)?\s+(?:of\s+)?circulation|lost\s+circulation|" \
       r"loss(?:es)?\s+(?:rate|\d)|loss(?:es)?\s+[\d.]+\s*(?:bbl|bph))"
# urutan = prioritas bila satu butir menyebut beberapa gejala
RULES = [
    ("Differential sticking", "STUCK", r"differential(?:ly)?\s+(?:stick|stuck)"),
    ("Stuck", "STUCK", r"\bstuck\b|\bstick(?:ing)?\s+pipe"),
    ("Influx", "CRITICAL", r"\binflux\b|\b(?:observ\w*|got|found|detect\w*|take|took)\s+(?:a\s+)?kick\b|\bwell\s+(?:is\s+)?flow(?:ing|ed)\b"),
    ("Loss", "WARNING", LOSS),
    ("Tight hole / sloughing", "ADVISORY", r"\bover\s*-?\s*pull\b|\btight\s+(?:hole|spot)|\bheld\s+up\b|\bset\s*-?\s*down\s+(?:weight|\d)|\bsloughing\b(?!\s+check)|\bcavings?\b"),
    ("Pack-off / poor hole cleaning", "ADVISORY", r"\bpack(?:ed|ing)?\s*-?\s*off\b|\bpressure\s+(?:spike|increas)\w*|\bspik(?:e|es|ing)\s+(?:of\s+)?(?:pump\s+)?pressure|\bstall\w*\b|\btorque\s+(?:spike|increas)\w*"),
]
RULES = [(c, lv, re.compile(p, re.I)) for c, lv, p in RULES]
# depth: "at depth 5390' MD", "at 5411 ftMD", "@ 5386 ft"; angka lain (psi, klbs) tidak diikuti ft / '
DEPTH = re.compile(r"(?:\bat|@|\bdepth|\bto|\bfrom|\bf/|\bt/)\s*(?:depth\s*)?(\d{1,2},\d{3}|\d{3,5})(?:\.\d+)?\s*(?:'|ft)", re.I)
MIDNIGHT = re.compile(r"=+\s*AFTER\s+MIDNIGHT.*", re.I | re.S)      # isi sesudahnya diulang di Time Log DDR esok hari
DEPTH_NEAR = 250                                                   # karakter: depth yang jauh dari gejala bukan miliknya
OP_KLB = re.compile(r"over\s*-?\s*pull\w*\D{0,12}(\d{1,3})\s*k", re.I)
OP_WARN_KLB = 40.0


class NotDDR(ValueError):
    """PDF terbaca tetapi bukan DDR dengan Time Log."""


def _clean(x) -> str:
    return re.sub(r"[ \t]+", " ", str(x or "")).strip()


def _com(row: list, i_com: int | None) -> str:
    """Kolom Com. Baris terakhir halaman kadang bergeser kolomnya → teks terpanjang."""
    v = _clean(row[i_com]) if i_com is not None and i_com < len(row) else ""
    longest = max((_clean(x) for x in row), key=len, default="")
    return v if len(v) >= 0.5 * len(longest) else longest


def table_rows(table: list[list]) -> list[dict]:
    """Satu tabel Time Log (hasil ekstraksi) → aktivitas: start, end, dur, activity, depth, com."""
    if len(table) < 2 or not _clean(table[0][0]).startswith("Time Log"):
        return []
    head = [_clean(c).replace("\n", " ") for c in table[1]]
    col = lambda name: next((i for i, h in enumerate(head) if h.startswith(name)), None)
    i_end, i_act, i_dep, i_com = col("End Time"), col("Activity"), col("Depth End"), col("Com")
    get = lambda r, i: _clean(r[i]) if i is not None and i < len(r) else ""
    out = []
    for r in table[2:]:
        start = _clean(r[0])
        if not CLOCK.match(start):
            if start and out:
                break                      # tabel berikutnya (Well Control, Kick, …) menempel di bawah Time Log
            continue
        end = get(r, i_end)
        dur = next((float(m.group(1)) for x in r[1:] if (m := DUR.match(_clean(x)))), None)
        dep = get(r, i_dep).replace(",", "")
        out.append({"start": start, "end": end if CLOCK.match(end) else None, "dur": dur,
                    "activity": get(r, i_act).replace("\n", "")[:24],
                    "depth": float(dep) if re.fullmatch(r"\d+(\.\d+)?", dep) else None, "com": _com(r, i_com)})
    return out


def with_times(rows: list[dict], day: datetime) -> list[dict]:
    """Jam → waktu lengkap (WIB, tanpa zona). Jam mulai yang mundur = lewat tengah malam."""
    prev, base = None, day
    for r in rows:
        h, m = map(int, r["start"].split(":"))
        t = base + timedelta(hours=h, minutes=m)
        if prev is not None and t < prev:
            base += timedelta(days=1)
            t += timedelta(days=1)
        prev = r["t0"] = t
        r["t1"] = None
        if r["end"]:
            h, m = map(int, r["end"].split(":"))
            r["t1"] = base + timedelta(hours=h, minutes=m)
            if r["t1"] <= t:
                r["t1"] += timedelta(days=1)
        elif r["dur"]:
            r["t1"] = t + timedelta(hours=r["dur"])
    return rows


def points(com: str) -> list[str]:
    """Butir catatan: dipisah di bullet awal baris; baris sambungan digabung."""
    out: list[str] = []
    for ln in com.split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        if re.match(r"^[-•●*>]\s*\S", ln) or not out:
            out.append(re.sub(r"^[-•●*>]\s*", "", ln))
        else:
            out[-1] += " " + ln
    return out


def depth_near(text: str, pos: int) -> float | None:
    """Kedalaman yang disebut paling dekat dengan gejala (satu butir sering memuat beberapa interval)."""
    c = [(abs(m.start(1) - pos), m.group(1)) for m in DEPTH.finditer(text)]
    c = [x for x in c if x[0] <= DEPTH_NEAR]
    return float(min(c)[1].replace(",", "")) if c else None


def find_symptom(text: str) -> tuple[str, str, int] | None:
    for cat, level, pat in RULES:
        for m in pat.finditer(text):
            if not NEG.search(text[:m.start()]):
                return cat, level, m.start()
    return None


_N = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
PSI_RX = re.compile(r"(?:pressure|spik\w*|increas\w*)[^.;\n]{0,60}?\bto\s+" + _N + r"(?:\s*-\s*" + _N + r")?\s*psi", re.I)
TQ_RX = re.compile(r"torque\b[^.;\n]{0,40}?\bfrom\b[^.;\n\d]{0,30}" + _N + r"\s*k[^\s]*\s*(?:to)\s*" + _N, re.I)
LOSS_RX = re.compile(_N + r"\s*(bph|bbl\s*/\s*hr|bbls?)\b", re.I)
MW_RX = re.compile(r"(?:increase|raise|weight\s*up)\w*\s+(?:the\s+)?MW\s+from\s+" + _N + r"\s*(?:ppg)?\s*to\s*" + _N, re.I)
SLOUGH_RX = re.compile(r"\b(major|medium|minor)\b[^.;\n]{0,25}\bsloughing|\bsloughing\b", re.I)
SIZE_RX = re.compile(r"size\s*:?\s*([\d.]+(?:\s*-\s*[\d.]+)?)\s*\"", re.I)


def _num(x: str) -> float:
    return float(x.replace(",", ""))


def _span(v: list[float], unit: str) -> str:
    lo, hi = min(v), max(v)
    return f"{lo:g}–{hi:g} {unit}" if hi > lo else f"{hi:g} {unit}"


def summarize(cat: str, texts: list[str], mds: list[float]) -> str:
    """Ringkasan pendek satu event (klien 14 Des: "sifatnya summary saja"): fakta berangka dari kalimat DDR, istilah lapangan
    apa adanya. Tanpa fakta yang dikenali → potongan kalimat di sekitar gejala. Tidak menambah kesimpulan."""
    t = " ".join(" ".join(x.split()) for x in texts)
    f = []
    if op := [float(x) for x in OP_KLB.findall(t)]:
        f.append(f"Overpull {_span(op, 'klb')}")
    if cat == "Loss" and (ls := LOSS_RX.findall(t)):
        f.append(f"Loss {_num(ls[0][0]):g} {ls[0][1].lower().replace(' ', '')}")
    if cat == "Influx" and (ls := LOSS_RX.findall(t)):
        f.append(f"Influx {_num(ls[0][0]):g} {ls[0][1].lower().replace(' ', '')}")
    if ps := [_num(x) for m in PSI_RX.findall(t) for x in m if x]:
        f.append(f"pressure up to {max(ps):g} psi")
    if m := TQ_RX.search(t):
        f.append(f"torque {_num(m[1]):g} → {_num(m[2]):g} klb·ft")
    if re.search(r"\bstall", t, re.I):
        f.append("TDS stall")
    if sl := list(SLOUGH_RX.finditer(t)):
        sev = next((s for s in ("major", "medium", "minor") if any((m[1] or "").lower() == s for m in sl)), "")
        size = SIZE_RX.findall(t)
        f.append(f"{sev} sloughing".strip() + (f" (cutting {size[-1].replace(' ', '')}\")" if size else ""))
    if re.search(r"unable\s+(?:to\s+)?(?:go|pass)", t, re.I):
        f.append("unable to go through")
    if m := MW_RX.search(t):
        f.append(f"MW {_num(m[1]):g} → {_num(m[2]):g} ppg")
    if cat in ("Stuck", "Differential sticking"):
        f.insert(0, cat)
    if not f:
        hit = next(((x, h) for x in texts if (h := find_symptom(x))), None)
        x, pos = (" ".join(hit[0].split()), hit[1][2]) if hit else (t, 0)
        a = max(x.rfind(". ", 0, pos) + 2, 0) if ". " in x[:pos] else 0
        f.append(x[a:a + 100].rstrip() + ("…" if len(x) > a + 100 else ""))
    out = ", ".join(f)
    return out[0].upper() + out[1:] + (f" @ {_span(mds, 'ft')}" if mds else "")


def events(rows: list[dict]) -> list[dict]:
    """Satu event per gejala per baris Time Log: butir yang mengulang gejala yang sama digabung, kalimat aslinya tetap disimpan."""
    out = []
    for r in rows:
        grp: dict[str, dict] = {}
        for p in points(MIDNIGHT.sub("", r["com"])):
            hit = find_symptom(p)
            if not hit:
                continue
            cat, level, pos = hit
            op = [float(x) for x in OP_KLB.findall(p)]
            if level == "ADVISORY" and op and max(op) >= OP_WARN_KLB:
                level = "WARNING"
            g = grp.setdefault(cat, {"level": level, "texts": [], "mds": []})
            if level == "WARNING" and g["level"] == "ADVISORY":
                g["level"] = level
            g["texts"].append(p[:1500])
            if (md := depth_near(p, pos)) is not None:
                g["mds"].append(md)
        for cat, g in grp.items():
            out.append({"onset": r["t0"], "end": r["t1"], "md": g["mds"][0] if g["mds"] else None, "level": g["level"], "category": cat,
                        "mode": r["activity"], "summary": summarize(cat, g["texts"], g["mds"]), "evidence": "\n".join(g["texts"])[:4000]})
    return out


def parse_ddr(content: bytes) -> dict:
    """PDF DDR → {date, wells, rows, events}."""
    import pdfplumber                       # impor di sini: hanya dipakai fitur ini
    import pypdfium2

    # deteksi tabel lambat (±1 detik/halaman): teks cepat dulu, hanya halaman ber-"Time Log" + kolom jam yang dibuka
    doc = pypdfium2.PdfDocument(content)
    txt = [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    doc.close()
    pages = [i for i, x in enumerate(txt) if re.search(r"Time\s+Log\s*[\r\n]", x) and re.search(r"Start\s+Time", x)]
    rows, text = [], ""
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        text = pdf.pages[0].extract_text() or "" if pdf.pages else ""
        for i in pages:
            for tb in pdf.pages[i].find_tables():
                rows += table_rows(tb.extract())
    m = re.search(r"Report Date:\s*(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if not m or not rows:
        raise NotDDR("Bukan DDR (Drilling Activity Report) dengan tabel Time Log, atau PDF hasil scan tanpa teks")
    day = datetime(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    with_times(rows, day)
    h = re.search(r"Surface UWI[^\n]*\n([^\n]+)", text)
    return {"date": day.date().isoformat(), "header": h.group(1) if h else "", "rows": rows, "events": events(rows)}


def same_well(header: str, name: str) -> bool:
    """Nama sumur di kepala DDR ("Balam Se Balam Se 00056 N1-O-63B BLSE00056 Class 2") cocok dengan sumur di sistem ("BLSE 0056")?"""
    def key(s):
        m = re.match(r"^(?:P_)?([A-Z]+)\D*0*(\d+)", s.upper().strip())
        return (m.group(1), int(m.group(2))) if m else None
    k = key(name)
    if not k:
        return False
    toks = header.split()
    cand = [key(t) for t in toks] + [key(f"{a}{b}") for a, b in zip(toks, toks[1:])]
    return any(c and c[1] == k[1] and (c[0].startswith(k[0]) or k[0].startswith(c[0])) for c in cand)
