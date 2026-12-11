"""Pipe tally per sumur (urut dari bit ke atas) dan profil bending vs bit depth untuk kolom Bending di Log vs depth.

Estimasi statis M = E·I·κ dari survey (tanpa kecepatan, getaran, buckling, efek stabilizer). Komponen yang berada di luar
jangkauan survey (di atas stasiun pertama / di bawah stasiun terakhir) tidak dihitung, bukan diekstrapolasi.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import bending as bd

PIPE = re.compile(r"\b(hwdp|hevi|heavy.?weight|dp|drill\s*pipe|casing|liner|csg|tubing)\b", re.I)
JAR = re.compile(r"\bjars?\b", re.I)
MAX_COMPS, MAX_TALLIES = 400, 30
KINDS = ("drill", "casing")   # drill = pipe / BHA tally (bending, hidraulika); casing = casing tally (running casing)


def _num(v, name, lo, hi, i, required=True):
    if v in (None, ""):
        if required:
            raise ValueError(f"baris {i + 1}: {name} wajib diisi")
        return None
    try:
        x = float(str(v).replace(",", ".")) if not isinstance(v, (int, float)) else float(v)
    except ValueError:
        raise ValueError(f"baris {i + 1}: {name} harus angka") from None
    if not lo <= x <= hi:      # nan juga ditolak
        raise ValueError(f"baris {i + 1}: {name} {x:g} di luar rentang {lo:g}–{hi:g}")
    return x


def clean(tallies: list[dict]) -> list[dict]:
    if len(tallies) > MAX_TALLIES:
        raise ValueError(f"maksimal {MAX_TALLIES} tally per sumur")
    out = []
    for t in tallies:
        name = str(t.get("name") or "").strip()[:64]
        if not name:
            raise ValueError("nama tally wajib diisi")
        comps, src = [], t.get("components") or []
        if not src or len(src) > MAX_COMPS:
            raise ValueError(f"{name}: isi 1–{MAX_COMPS} komponen")
        for i, c in enumerate(src):
            nm = str(c.get("name") or "").strip()[:80]
            if not nm:
                raise ValueError(f"{name}, baris {i + 1}: nama komponen wajib diisi")
            try:
                od, idd = _num(c.get("od"), "OD", 1, 40, i), _num(c.get("id"), "ID", 0.1, 40, i)
                ln = _num(c.get("length"), "panjang", 0.01, 40000, i, required=i != len(src) - 1)
                ppf = _num(c.get("ppf"), "berat", 0.1, 1000, i, required=False)
                if idd >= od:
                    raise ValueError(f"baris {i + 1}: ID harus < OD")
            except ValueError as e:
                raise ValueError(f"{name}, {e}") from None
            comps.append({"name": nm, "od": od, "id": idd, "ppf": ppf, "length": ln})
        since = t.get("since") or None
        if since:
            try:
                ts = pd.Timestamp(since)
                since = (ts.tz_localize("Asia/Jakarta") if ts.tzinfo is None else ts.tz_convert("Asia/Jakarta")).isoformat()
            except ValueError:
                raise ValueError(f"{name}: waktu mulai tidak valid") from None
        kind = t.get("kind") or "drill"
        if kind not in KINDS:
            raise ValueError(f"{name}: jenis tally harus drill atau casing")
        out.append({"name": name, "kind": kind, "since": since, "note": str(t.get("note") or "").strip()[:200], "components": comps})
    if len({t["name"] for t in out}) != len(out):
        raise ValueError("nama tally tidak boleh sama")
    return sorted(out, key=lambda t: t["since"] or "")


def pick(tallies: list[dict], at, kind: str | None = "drill") -> int | None:
    """Indeks tally (jenis `kind`) yang berlaku pada waktu `at` (mulai terbaru ≤ at); tanpa waktu = berlaku dari awal."""
    best, first = None, None
    for i, t in enumerate(tallies):
        if kind and (t.get("kind") or "drill") != kind:
            continue
        first = i if first is None else first
        if not t["since"] or at is None or pd.Timestamp(t["since"]) <= pd.Timestamp(at):
            best = i
    return best if best is not None else first


def by_name(tallies: list[dict] | None, name: str) -> dict | None:
    return next((t for t in tallies or [] if t["name"] == name), None)


def summary(t: dict) -> dict:
    comps = t["components"]
    ods = [c["od"] for c in comps if c.get("od")]
    ids = [c["id"] for c in comps if c.get("id")]
    od = max(set(ods), key=ods.count) if ods else None
    return {"name": t["name"], "kind": t.get("kind") or "drill", "since": t.get("since"), "n": len(comps),
            "length_ft": round(sum(c["length"] or 0 for c in comps), 1), "od": od,
            "id": min((c["id"] for c in comps if c.get("od") == od and c.get("id")), default=min(ids) if ids else None)}


BIT = re.compile(r"\bbit\b(?!\s*sub)|\bpdc\b|tricone", re.I)
PWD = re.compile(r"\ba?pwd\b|arcvision", re.I)
BIT_TOL_IN = 0.26


def bit_size(tally: dict) -> float | None:
    """Ukuran bit dari nama komponen ('12 1/4" PDC Bit'); OD bit di tally sering OD shank (8,5" untuk bit 12-1/4")."""
    from .tally_file import size_in
    for c in (tally.get("components") or [])[:3]:
        if BIT.search(c["name"]):
            return size_in(c["name"]) or size_in(c["name"], lead=False) or c.get("od")
    return None


def pwd_offset(tally: dict) -> float | None:
    """Jarak bit → tengah komponen PWD (ft); None bila tidak ada PWD di tally."""
    d = 0.0
    for c in tally.get("components") or []:
        if PWD.search(c["name"]) and c.get("length"):
            return round(d + c["length"] / 2, 1)
        d += c.get("length") or 0.0
    return None


def for_hole(tallies: list[dict] | None, hole_size: float | None, t=None) -> dict | None:
    """Pipe / BHA tally yang cocok untuk satu section: ukuran bit = ukuran lubang; terbaru yang sudah berlaku di waktu `t`
    (t kosong = terbaru). Tally tanpa 'berlaku sejak' dipakai hanya bila tidak ada yang bertanggal."""
    if not hole_size:
        return None
    ok = []
    for x in tallies or []:
        b = bit_size(x) if (x.get("kind") or "drill") == "drill" else None
        if b is None or abs(b - hole_size) > BIT_TOL_IN:
            continue
        since = pd.Timestamp(x["since"]) if x.get("since") else None
        if since is not None and since.tzinfo is None:
            since = since.tz_localize("Asia/Jakarta")
        if since is not None and t is not None and since > pd.Timestamp(t):
            continue
        ok.append((since is not None, since.timestamp() if since is not None else 0.0, x))
    return max(ok, key=lambda r: r[:2])[2] if ok else None


def profile(sv: pd.DataFrame, comps: list[dict], step: float = 10.0) -> dict:
    """BHA bawah = komponen dari bit sampai sebelum HWDP / DP / casing pertama; jar = komponen bernama jar; string = semuanya."""
    sv = sv.dropna(subset=["md", "inc", "azi"])
    if len(sv) < 2:
        raise ValueError("butuh survey (MD, Inc, Azi) minimal 2 stasiun")
    lo, hole = float(sv["md"].min()), bd.Hole(bd.prep_survey(sv))
    length = np.array([c["length"] if c["length"] is not None else 1e6 for c in comps])
    edge = np.concatenate([[0.0], np.cumsum(length)])
    inertia = np.array([np.pi / 64 * (c["od"] ** 4 - c["id"] ** 4) for c in comps])
    first_pipe = next((i for i, c in enumerate(comps) if PIPE.search(c["name"])), len(comps))
    n_bha = max(first_pipe, 1)
    jars = [i for i, c in enumerate(comps) if JAR.search(c["name"])]
    r = lambda v: None if v is None or not np.isfinite(v) else round(float(v), 2)  # noqa: E731
    rows = []
    for bit in np.arange(np.ceil(lo / step) * step, hole.td + 0.1, step):
        d = np.arange(0.5, bit - lo, 1.0)                  # jarak dari bit, 1 ft
        d = d[d < edge[-1]]
        if not len(d):
            continue
        ci = np.searchsorted(edge, d, side="right") - 1
        m = bd.E_STEEL * inertia[ci] * hole.kappa(bit - d) / 12.0 / 12000.0
        bha, jar = m[ci < n_bha], m[np.isin(ci, jars)]
        k = int(m.argmax())
        # BHA yang belum seluruhnya di dalam jangkauan survey tidak ditampilkan (rata-ratanya menyesatkan)
        full = bit - edge[n_bha] >= lo if edge[n_bha] < 1e6 else True
        rows.append({"bit": float(bit), "bha_max": r(bha.max()) if full and len(bha) else None,
                     "bha_avg": r(bha.mean()) if full and len(bha) else None, "jar": r(jar.max()) if len(jar) else None,
                     "str_max": r(m[k]), "str_at": r(bit - d[k]), "str_comp": comps[int(ci[k])]["name"]})
    return {"rows": rows, "bha_len": r(edge[n_bha]) if edge[n_bha] < 1e6 else None,
            "jar_from": r(edge[jars[0]]) if jars else None, "jar_to": r(edge[jars[0] + 1]) if jars else None,
            "survey_from": r(lo), "survey_to": r(hole.td)}
