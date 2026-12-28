"""Geser kedalaman PPFG per marker formasi (klien 28 Des, BEKA 0259: top formasi aktual dari LWD SLB resistivity + GR).

Praktik: nilai ppg per formasi (PP, SFG, FG, …) tidak berubah; tiap interval digeser supaya top-nya jatuh di MD marker
aktual. Di antara dua marker MD direntangkan / dipadatkan linear. Di atas marker pertama: tetap sampai top formasi PPFG
sebelumnya (formasi yang sudah di-casing tidak ikut berubah), lalu direntangkan linear ke marker pertama. Di bawah marker
terakhir: geser konstan sebesar selisih marker terakhir. TVD dihitung ulang dari survey aktual pada MD baru; di luar
rentang survey TVD lama + selisih di ujung survey (lanjutan lintasan rencana). Hasilnya selalu versi draft baru.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

VALUE_COLS = ("pp", "sfg", "fg_min", "fg_max", "shmax", "obg")


def _key(s: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(s or "").strip().upper())


def ppfg_tops(df: pd.DataFrame) -> list[dict]:
    """Top formasi di PPFG: baris pertama tiap nama formasi (kolom formation hanya terisi di baris top)."""
    d = df.sort_values("md")
    f = d["formation"].where(d["formation"].astype(str).str.strip().ne("") & d["formation"].notna()) if "formation" in d else None
    if f is None:
        return []
    out, seen = [], set()
    for md, tvd, name in zip(d["md"], d.get("tvd", pd.Series(np.nan, index=d.index)), f):
        if name is None or (isinstance(name, float) and np.isnan(name)) or str(name) in ("None", "nan"):
            continue
        k = _key(name)
        if k in seen:
            continue
        seen.add(k)
        out.append({"name": str(name), "md": float(md), "tvd": None if pd.isna(tvd) else float(tvd)})
    return out


def match_top(name: str, tops: list[dict]) -> dict | None:
    """Nama sama (abaikan huruf besar/spasi); bila tidak ada, satu-satunya top PPFG yang diawali nama tabel
    (mis. tabel 'T_DUR' → PPFG 'T_DURI'; tabel 'T_MN2420_S2' tidak cocok ke 'T_MN2420_S')."""
    k = _key(name)
    if not k:
        return None
    same = [t for t in tops if _key(t["name"]) == k]
    if same:
        return same[0]
    pref = [t for t in tops if _key(t["name"]).startswith(k)] if len(k) >= 4 else []
    return pref[0] if len(pref) == 1 else None


def _num(v) -> float | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"angka tidak valid: {v!r}") from None
    return None if np.isnan(x) else x


def resolve(markers: list[dict], df: pd.DataFrame) -> tuple[list[dict], dict | None]:
    """Marker → titik ikat (MD rencana → MD aktual). MD rencana = top formasi PPFG bila namanya cocok, selain itu dari tabel."""
    tops = ppfg_tops(df)
    anchors = []
    for i, m in enumerate(markers):
        if m.get("use") is False:
            continue
        name = str(m.get("name") or "").strip()
        act = _num(m.get("md_actual"))
        if act is None:
            continue
        top = match_top(name, tops)
        plan_tab = _num(m.get("md_plan"))
        if top is not None:
            plan, src = top["md"], "ppfg"
        elif plan_tab is not None:
            plan, src = plan_tab, "tabel"
        else:
            raise ValueError(f"Baris {i + 1} ({name or '—'}): bukan top formasi di PPFG, isi MD rencana")
        anchors.append({"name": name, "ppfg_name": top["name"] if top else None, "plan_md": plan, "plan_md_table": plan_tab,
                        "actual_md": act, "source": src})
    if not anchors:
        raise ValueError("Tidak ada marker dengan MD aktual")
    anchors.sort(key=lambda a: a["plan_md"])
    for p, q in zip(anchors, anchors[1:]):
        if q["plan_md"] - p["plan_md"] < 0.01:
            raise ValueError(f"{p['name']} dan {q['name']} punya MD rencana sama ({p['plan_md']:g})")
        if q["actual_md"] <= p["actual_md"]:
            raise ValueError(f"{q['name']}: MD aktual {q['actual_md']:g} tidak lebih dalam dari {p['name']} ({p['actual_md']:g}), "
                             f"padahal di rencana lebih dalam; hapus centang salah satunya")
    # titik tetap: top formasi PPFG terakhir di atas marker pertama (formasi yang sudah di-casing tidak berubah)
    first = anchors[0]["plan_md"]
    used = {a["ppfg_name"] for a in anchors if a["ppfg_name"]}
    above = [t for t in tops if t["md"] < first - 0.01 and t["name"] not in used]
    fixed = above[-1] if above else None
    if fixed is None and float(df["md"].min()) < first - 0.01:
        fixed = {"name": None, "md": float(df["md"].min())}
    if fixed is not None and anchors[0]["actual_md"] <= fixed["md"]:
        raise ValueError(f"{anchors[0]['name']}: MD aktual {anchors[0]['actual_md']:g} di atas titik tetap "
                         f"{fixed['name'] or 'awal PPFG'} ({fixed['md']:g})")
    return anchors, fixed


def mapping(anchors: list[dict], fixed: dict | None):
    xp = ([fixed["md"]] if fixed else []) + [a["plan_md"] for a in anchors]
    fp = ([fixed["md"]] if fixed else []) + [a["actual_md"] for a in anchors]
    xp, fp = np.asarray(xp, float), np.asarray(fp, float)
    tail = fp[-1] - xp[-1]
    head = fp[0] - xp[0]

    def f(md):
        md = np.asarray(md, float)
        out = np.interp(md, xp, fp)
        out = np.where(md > xp[-1], md + tail, out)
        return np.where(md < xp[0], md + head, out)
    return f


def shift(df: pd.DataFrame, markers: list[dict], survey: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """PPFG baru (kolom sama, nilai sama, md & tvd baru) + ringkasan untuk pratinjau."""
    if df.empty:
        raise ValueError("PPFG kosong")
    d = df.sort_values("md").reset_index(drop=True).copy()
    anchors, fixed = resolve(markers, d)
    f = mapping(anchors, fixed)
    old_md = d["md"].to_numpy(float)
    new_md = f(old_md)
    old_tvd = d["tvd"].to_numpy(float) if "tvd" in d else np.full(len(d), np.nan)
    new_tvd = old_tvd.copy()
    n_sv = 0
    sv = None
    if survey is not None and len(survey) >= 2:
        sv = survey.dropna(subset=["md", "tvd"]).sort_values("md")
        if len(sv) < 2:
            sv = None
    if sv is not None:
        s0, s1 = float(sv["md"].iloc[0]), float(sv["md"].iloc[-1])
        inside = (new_md >= s0) & (new_md <= s1)
        new_tvd[inside] = np.interp(new_md[inside], sv["md"], sv["tvd"])
        n_sv = int(inside.sum())
        below = new_md > s1
        if below.any():
            # MD lama yang setelah digeser jatuh tepat di ujung survey → selisih TVD di sana dipakai ke bawah
            ok = ~np.isnan(old_tvd)
            old_at = np.interp(np.interp(s1, new_md, old_md), old_md[ok], old_tvd[ok]) if ok.sum() >= 2 else np.nan
            delta = float(sv["tvd"].iloc[-1]) - old_at if not np.isnan(old_at) else 0.0
            new_tvd[below] = old_tvd[below] + delta
    d["md"] = np.round(new_md, 2)
    d["tvd"] = np.round(new_tvd, 2)

    def tvd_at(md, xs, ys):
        ok = ~np.isnan(ys)
        return None if ok.sum() < 2 else round(float(np.interp(md, xs[ok], ys[ok])), 2)
    rows = []
    for a in anchors:
        pt, at = tvd_at(a["plan_md"], old_md, old_tvd), tvd_at(a["actual_md"], new_md, new_tvd)
        rows.append({**a, "shift_md": round(a["actual_md"] - a["plan_md"], 2), "plan_tvd": pt, "actual_tvd": at,
                     "shift_tvd": None if pt is None or at is None else round(at - pt, 2)})
    info = {"markers": rows, "fixed": fixed, "rows": len(d), "tvd_from_survey": n_sv,
            "survey_end_md": None if sv is None else float(sv["md"].iloc[-1]),
            "tail_shift_md": round(anchors[-1]["actual_md"] - anchors[-1]["plan_md"], 2),
            "md_range": [round(float(d["md"].min()), 1), round(float(d["md"].max()), 1)]}
    return d, info
