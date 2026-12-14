"""Cek kesiapan training per sumur (klien 12 Des: "syarat training", "kadang ada yang kurang lengkap").

Training tidak berhenti bila data kurang: fitur kosong diisi nilai tengah sumur lain dan baris tanpa MW dibuang. Cek ini
memakai dataset dan aturan label yang SAMA dengan training (well_frame + labeled), lalu menyatakan apa yang kurang.
PV/YP, wellbore geometry, dan PPFG bukan fitur model: tidak dicek.

Kualitas label (klien 13 Des: "kualitas data bagaimana") dinilai terpisah dari kelengkapan dan TIDAK mengubah status
maupun pilihan sumur training: selisih ECD − MW yang tinggi bisa nyata, jadi hanya ditandai untuk dicek manusia.
"""
from __future__ import annotations

import json
import threading

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.data import load_survey
from ..models import IngestFile, MudWeight, MudWeightChange, Survey, Well
from .pipeline import labeled, misread_ecd, well_frame

MIN_LABEL = 500          # ±4 jam pompa hidup pada resolusi 30 detik
MISS = 0.05              # bagian baris berlabel yang boleh kosong
SURVEY_GAP_FT = 300      # di bawah stasiun terakhir TVD tertahan di nilai stasiun itu (MANGGA 0004: TVD 739 di MD 4.907)
BELOW_MW = 0.10
SPIKE_PPG = 3.0          # ECD − MW di atas ini = lonjakan (BEKA-255: ECD 12–19 ppg pada MW 9,3)
SPIKE_FRAC = 0.01
HIGH_PPG = 1.5           # median ECD − MW per selang kedalaman; umumnya 0,3–1,2 ppg
BIN_FT, BIN_MIN = 400, 20
RIG = {"rpm": "RPM", "wob": "WOB", "rop": "ROP", "hookload": "hookload", "torque": "torque"}
LABELS = {"rec01": "Rec 01 time base", "rec02": "Rec 02 ECD terukur", "mw": "Mud weight", "label": "Titik siap dilatih",
          "survey": "Survey (Rec 07)", "hole": "Ukuran lubang (Section & lubang)", "quality": "Mutu data", "depth": "Kedalaman"}


def label_quality(d: pd.DataFrame) -> dict:
    """Mutu label ECD dari baris siap latih: status ok / check, sebaran ECD − MW, dan alasan bila perlu dicek."""
    notes: list[dict] = []
    bad = misread_ecd(d)
    if bad.any():                # otomatis tidak ikut training (pipeline.run_training); sisanya yang dinilai di bawah
        notes.append({"code": "ecd_misread", "status": "ok",
                      "v": {"n": int(bad.sum()), "pct": round(100 * float(bad.mean()), 1), "max": round(float(d["ecd"][bad].max()), 1)}})
        d = d[~bad]
    x = d["ecd"] - d["mw"]
    spike = x > SPIKE_PPG
    n = int(spike.sum())
    if n:
        notes.append({"code": "ecd_spike", "status": "warn" if n > SPIKE_FRAC * len(d) else "ok",
                      "v": {"n": n, "pct": round(100 * n / len(d), 1), "max": round(float(d["ecd"][spike].max()), 1)}})
    runs: list[dict] = []        # selang berurutan dengan selisih tinggi digabung
    y = x[~spike]
    for b, g in y.groupby(d["bit_depth"][~spike] // BIN_FT * BIN_FT):
        if len(g) < BIN_MIN or g.median() <= HIGH_PPG:
            continue
        med = round(float(g.median()), 2)
        if runs and runs[-1]["to"] == int(b):
            runs[-1].update(to=int(b) + BIN_FT, d=max(runs[-1]["d"], med))
        else:
            runs.append({"from": int(b), "to": int(b) + BIN_FT, "d": med})
    notes += [{"code": "ecd_high", "status": "warn", "v": r} for r in runs]
    return {"status": "check" if any(c["status"] == "warn" for c in notes) else "ok", "notes": notes,
            "p5": round(float(x.quantile(0.05)), 2), "med": round(float(x.median()), 2), "p95": round(float(x.quantile(0.95)), 2)}


def evaluate(df: pd.DataFrame, survey: pd.DataFrame) -> dict:
    """status: ready (lengkap), partial (bisa dilatih, ada yang diisi perkiraan), blocked (tidak ikut training)."""
    checks: list[dict] = []

    def add(key, status, code="ok", **v):
        checks.append({"key": key, "label": LABELS[key], "status": status, "code": code, "v": v})

    need = [c for c in ("flow_in", "spp", "bit_depth") if c not in df or not df[c].notna().any()] if len(df) else ["flow_in"]
    if need:
        add("rec01", "fail", "no_rig")
        return {"status": "blocked", "n_label": 0, "checks": checks}
    base, d = labeled(df, need_mw=False), labeled(df)
    n, nb = len(d), len(base)
    ref = d if n else base
    miss = [lb for c, lb in RIG.items() if len(ref) and (c not in ref or ref[c].isna().mean() > MISS)]
    add("rec01", "warn" if miss else "ok", "rig_missing" if miss else "ok", list=", ".join(miss))
    if nb == 0:
        add("rec02", "fail", "no_ecd")
        return {"status": "blocked", "n_label": 0, "checks": checks}
    add("rec02", "ok", "count", n=nb)
    no_mw = int((~base["mw"].between(7, 20)).sum())
    add("mw", "fail" if no_mw == nb else "warn" if no_mw > MISS * nb else "ok", "no_mw" if no_mw == nb else "mw_part" if no_mw else "ok", n=no_mw)
    if no_mw == nb:
        return {"status": "blocked", "n_label": 0, "checks": checks}
    add("label", "fail" if n == 0 else "warn" if n < MIN_LABEL else "ok", "count", n=n)
    if n:
        deepest = survey["md"].max() if len(survey) else None
        bit = float(d["bit_depth"].quantile(0.99))        # tahan lonjakan bit depth (AMPUH 0036: 26.273 ft)
        if d["inc_bit"].isna().mean() > MISS:
            add("survey", "warn", "no_survey")
        elif deepest is not None and (d["bit_depth"] > deepest + SURVEY_GAP_FT).mean() > MISS:
            add("survey", "warn", "survey_short", md=round(float(deepest)), bit=round(bit))
        else:
            add("survey", "ok", "stations", n=len(survey))
        hm = float(d["hole_size"].isna().mean())
        add("hole", "warn" if hm > MISS else "ok", "no_hole" if hm > MISS else "ok", pct=round(hm * 100))
        below = nb - no_mw - n
        glitch = int((d["bit_depth"] > d["hole_reached"] + 100).sum()) if "hole_reached" in d else 0
        if glitch:
            add("depth", "warn" if glitch > 0.01 * n else "ok", "depth_jump", n=glitch)
        add("quality", "warn" if below > BELOW_MW * (nb - no_mw) else "ok", "below_mw" if below else "ok", n=below,
            pct=round(100 * below / (nb - no_mw)))
    st = {c["status"] for c in checks}
    return {"status": "blocked" if "fail" in st else "partial" if "warn" in st else "ready", "n_label": n, "checks": checks,
            "quality": label_quality(d) if n else None}


_cache: dict[int, tuple[str, dict]] = {}
_lock = threading.Lock()       # satu sumur dimuat pada satu waktu (RAM)


def _sig(db: Session, w: Well) -> str:
    """Berubah bila data sumur berubah: file, MW, survey, section."""
    q = lambda m, *c: [str(x) for x in db.execute(select(func.count(m.id), func.max(m.id), *c).where(m.well_id == w.id)).one()]  # noqa: E731
    return json.dumps([q(IngestFile, func.sum(IngestFile.rows)), q(MudWeight, func.sum(MudWeight.mw)), q(MudWeightChange, func.sum(MudWeightChange.mw)),
                       q(Survey, func.sum(Survey.md)), w.sections or []], sort_keys=True, default=str)


def readiness(db: Session, w: Well, force: bool = False) -> dict:
    with _lock:
        sig = _sig(db, w)
        hit = _cache.get(w.id)
        if not force and hit and hit[0] == sig:
            return hit[1]
        out = {"id": w.id, "name": w.name, "role": w.role, **evaluate(well_frame(db, w), load_survey(db, w.id))}
        _cache[w.id] = (sig, out)
        return out
