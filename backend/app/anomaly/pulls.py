"""Overpull / set-down per tarikan dari data rinci (2 detik) — klien 19 Des 2026.

Detektor umum memakai data per bucket ≥ 30 detik (60 detik untuk rentang ±10 hari). Satu tarikan stand ±50 detik,
sehingga bucket mencampur waktu di slips (berat block ±26 klb) dan menarik (±127 klb): pick-up "normal" terbaca ±78 klb
dan tarikan biasa terbaca overpull +48 (KOTABATAK 16 Des). Di sini setiap tarikan dinilai dari data 2 detik."""
from __future__ import annotations

import numpy as np
import pandas as pd


def trip_pulls(df: pd.DataFrame, o: dict, run_no: int | None = None) -> list[dict]:
    """Overpull / set-down setelah TD dari data 2 detik per tarikan (stand / joint) — klien 19 Des: detektor umum memakai
    rata-rata 60 detik untuk rentang 10 hari, bucket bercampur slips (±26 klb) dan menarik (±127 klb) sehingga pick-up
    "normal" terbaca ±78 klb dan tarikan biasa terbaca overpull +48.
    Definisi klien: pick-up weight = berat saat menarik stabil; overpull = hookload − pick-up weight (≥ 10 klbf dicatat).
      tarikan  = pipa bergerak (|v| > 3 ft/mnt) dan hookload > berat block setempat (kuantil 5 % per jam) + 30 klb, ≥ 14 detik
      stabil   = median hookload tarikan tanpa 4 detik awal (lepas slips) dan 6 detik akhir (slips mulai menahan)
      acuan    = median nilai stabil 5 tarikan sebelumnya: arah & mode (putar / pompa) sama, ≤ 60 mnt, ±300 ft, ≥ 60 % berat
                 stabil tarikan ini; minimal 3
      overpull = maks hookload saat naik − acuan pick-up;  set-down = acuan slack-off − min hookload saat turun"""
    if df is None or df.empty or "hookload" not in df or "bit_depth" not in df or df["hookload"].notna().sum() < 50:
        return []
    d = df[["hookload", "bit_depth"]].copy()
    d["rpm"] = df["rpm"] if "rpm" in df else 0.0
    d["flow"] = df["flow_in"] if "flow_in" in df else 0.0
    d = d.dropna(subset=["hookload", "bit_depth"])
    h = d["hookload"]
    # berat block (di slips) setempat: kuantil 5 % per jam — untuk rentang panjang (Live Monitor 10 hari) satu nilai
    # global terlalu rendah (rig diam / tanpa pipa) sehingga waktu di slips terbaca "menarik" (KOTABATAK 16 Des 04:23)
    blk = h.rolling("60min", min_periods=30).quantile(0.05).bfill().fillna(float(h.quantile(0.05)))
    dts = d.index.to_series().diff().dt.total_seconds()
    v = (d["bit_depth"].diff() / dts * 60).where(dts <= 10).rolling(3, center=True, min_periods=1).median()
    free = h > blk + 30            # di atas block + satu stand tergantung di elevator (RIH: block naik ±34 klb)
    out: list[dict] = []
    for dirn, mask in (("up", (v < -3) & free), ("down", (v > 3) & free)):
        grp = (mask != mask.shift()).cumsum()
        segs = []
        for _, s in d[mask].groupby(grp[mask]):
            if len(s) < 8 or (s.index[-1] - s.index[0]).total_seconds() < 14:
                continue
            # tanpa 4 detik awal (lepas slips / akselerasi) dan 6 detik akhir (pengereman, slips mulai menahan);
            # puncak / lembah = rata-rata 4 detik supaya satu sampel bising tidak dihitung
            core = s.iloc[2:-3]
            hh = core["hookload"].rolling(2).mean().dropna()
            if hh.empty:
                continue
            k = hh.idxmax() if dirn == "up" else hh.idxmin()
            segs.append({"t": k, "t0": s.index[0], "t1": s.index[-1], "steady": float(core["hookload"].median()),
                         "ext": float(hh.loc[k]), "md": float(core.at[k, "bit_depth"]),
                         "mode": (bool((s["rpm"].fillna(0) > 5).mean() > 0.5), bool((s["flow"].fillna(0) > 50).mean() > 0.5))})
        for i, sg in enumerate(segs):
            # acuan sebanding: 60 menit terakhir, ±300 ft, berat stabil ≥ 60 % tarikan ini (saat RIH, gerak naik pendek
            # dengan satu stand di elevator ±49 klb bukan pick-up weight string — KOTABATAK 16 Des 04:23)
            prev = [x["steady"] for x in segs[max(0, i - 15):i]
                    if x["mode"] == sg["mode"] and (sg["t0"] - x["t1"]).total_seconds() <= 3600
                    and abs(x["md"] - sg["md"]) <= 300 and x["steady"] >= 0.6 * sg["steady"]][-5:]
            if len(prev) < 3:
                continue
            ref = float(np.median(prev))
            amt = sg["ext"] - ref if dirn == "up" else ref - sg["ext"]
            if amt < o["wiper_klb"]:
                continue
            up = dirn == "up"
            out.append({"detector": "overpull" if up else "tag", "label": "Overpull P/U" if up else "Tag / set-down",
                        "level": "WARNING" if amt >= o["wiper_warn_klb"] else "ADVISORY",
                        "start": sg["t"].isoformat(), "end": sg["t1"].isoformat(), "md": sg["md"],
                        # tag: nilai = besar set-down (baseline 0) agar amt = value − baseline sama untuk keduanya
                        "value": round(sg["ext"], 1) if up else round(amt, 1), "baseline": round(ref, 1) if up else 0.0,
                        "hook": round(sg["ext"], 1), "ref": round(ref, 1), "state": "TRIP", "src": "2s", "run": run_no,
                        "summary": (f"Hookload {'P/U' if up else 'S/O'} {sg['ext']:.0f} vs {ref:.0f} klb "
                                    f"({'pick-up' if up else 'slack-off'} 5 tarikan sebelumnya) → {'overpull' if up else 'set-down'} {amt:.0f} klb")})
    return sorted(out, key=lambda x: x["start"])
