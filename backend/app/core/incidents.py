"""Ringkasan kejadian: WARNING/CRITICAL yang berdekatan (waktu & kedalaman) jadi satu kejadian, lalu zona kedalaman berulang.

Untuk sumur yang tidak dipantau terus-menerus: puluhan indikasi diringkas menjadi beberapa kejadian. Bukan vonis penyebab.
"""
from __future__ import annotations

import pandas as pd

GAP_MIN = 30.0        # indikasi berjarak ≤ ini (menit) = kejadian yang sama
MD_GAP_FT = 50.0      # … dan kedalamannya berdekatan
ZONE_GAP_FT = 30.0    # jarak antar kejadian dalam satu zona
ZONE_SPAN_FT = 100.0  # lebar maksimum satu zona
LEVELS = ("WARNING", "CRITICAL")


def group(detections: list[dict]) -> list[dict]:
    """Urut waktu. `strong` = ≥ 2 jenis indikator berbeda dalam satu kejadian."""
    out: list[dict] = []
    for d in sorted((d for d in detections if d.get("level") in LEVELS), key=lambda d: pd.Timestamp(d["start"])):
        s, e, md = pd.Timestamp(d["start"]), pd.Timestamp(d["end"]), d.get("md")
        md = None if md is None or pd.isna(md) else float(md)
        for g in reversed(out):
            near = md is None or g["md_min"] is None or g["md_min"] - MD_GAP_FT <= md <= g["md_max"] + MD_GAP_FT
            if near and (s - g["_end"]).total_seconds() / 60 <= GAP_MIN:
                break
        else:
            g = {"_start": s, "_end": e, "md_min": None, "md_max": None, "n": 0, "labels": {}, "level": "WARNING"}
            out.append(g)
        g["_end"] = max(g["_end"], e)
        g["n"] += 1
        g["labels"][d["label"]] = g["labels"].get(d["label"], 0) + 1
        if d["level"] == "CRITICAL":
            g["level"] = "CRITICAL"
        if md is not None:
            g["md_min"] = md if g["md_min"] is None else min(g["md_min"], md)
            g["md_max"] = md if g["md_max"] is None else max(g["md_max"], md)
    return [{"start": g["_start"].isoformat(), "end": g["_end"].isoformat(), "md_min": g["md_min"], "md_max": g["md_max"],
             "n": g["n"], "labels": [{"label": k, "n": v} for k, v in g["labels"].items()], "level": g["level"],
             "strong": len(g["labels"]) >= 2} for g in out]


def zones(incidents: list[dict]) -> list[dict]:
    """Zona kedalaman dengan ≥ 2 kejadian terpisah waktu, yang paling sering dulu."""
    zs: list[dict] = []
    for g in sorted((g for g in incidents if g["md_min"] is not None), key=lambda g: g["md_min"]):
        z = zs[-1] if zs else None
        if z and g["md_min"] - z["md_max"] <= ZONE_GAP_FT and max(g["md_max"], z["md_max"]) - z["md_min"] <= ZONE_SPAN_FT:
            z["md_max"] = max(z["md_max"], g["md_max"])
            z["items"].append(g)
        else:
            zs.append({"md_min": g["md_min"], "md_max": g["md_max"], "items": [g]})
    out = []
    for z in zs:
        if len(z["items"]) < 2:
            continue
        it = sorted(z["items"], key=lambda g: g["start"])
        out.append({"md_min": z["md_min"], "md_max": z["md_max"], "n": len(it), "strong": sum(g["strong"] for g in it),
                    "first": it[0]["start"], "last": it[-1]["end"], "labels": sorted({x["label"] for g in it for x in g["labels"]})})
    return sorted(out, key=lambda z: (-z["n"], -z["strong"]))
