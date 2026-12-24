"""Validasi forecast ECD (lookback) — usulan klien 19 Des.

Pertanyaan: sampai berapa jam ke depan ramalan ECD masih bisa dipercaya (maximum reliable forecast horizon)?

Dua sumber:
  1. Uji bergulir historis: di setiap jam potong T (tiap `step_h` jam, pompa hidup, PWD valid) data sesudah T
     disembunyikan, lalu diramal `horizon_h` jam dengan tiga skenario:
       - "model"   = ECD ⓥ dari parameter aktual per 30 dtk (flow, RPM, WOB, ROP, kedalaman), kalibrasi PWD dibekukan
                     di T → kemampuan model murni (parameter sempurna)
       - "actual"  = mesin forecast dengan rencana kasar per jam dari data aktual (seperti mengisi rencana dengan baik)
       - "hold"    = parameter acuan 1 jam terakhir dibiarkan (forecast tanpa rencana)
     model → actual = galat penyederhanaan rencana per jam; actual ↔ hold = pengaruh deviasi parameter rencana vs aktual.
     KOTABATAK: rencana per jam memakai ROP rata-rata (termasuk sambung pipa) dan RPM median 0 saat sliding → ECD
     ramalan turun di bawah MW; itu sebabnya skenario "model" dipisah.
  2. Snapshot: setiap forecast yang dijalankan pengguna disimpan dan dinilai begitu PWD aktual tersedia.

Pembanding (baseline): "ECD tetap" = PWD valid terakhir sebelum T dibiarkan sepanjang horizon.
PWD dibandingkan pada jam yang sama dengan bacaannya: model ECD ⓥ dilatih dari bacaan PWD (di sensor, offset di
belakang bit), jadi ramalan dan bacaan mewakili titik yang sama. PWD beku (stale), di luar 7–20 ppg, dan pompa mati
(termasuk sambung pipa) tidak dinilai.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import get_settings
from . import forecast as fc

BINS = [(0, 30), (30, 60), (60, 120), (120, 240)]       # menit sesudah T
BIN_LABEL = {(0, 30): "0–30 mnt", (30, 60): "30–60 mnt", (60, 120): "1–2 jam", (120, 240): "2–4 jam"}
TOL = 0.2         # bawaan; klien 19 Des: bisa diubah (target ditetapkan Engineering/RTO PHR)
TARGET = 0.8      # horizon andal: ≥ 80 % dalam ±toleransi; horizon unggul: juga MAE < ECD tetap
TOLS = (0.05, 0.1, 0.2)   # selalu ditampilkan berdampingan. PWD KOTABATAK (pompa stabil, ±1 bacaan/mnt): rentang 10 mnt
                          # median 0,11 ppg, p90 0,23 → di bawah ±0,1 lebih banyak mengukur fluktuasi PWD


def valid_pwd(df: pd.DataFrame) -> pd.Series:
    """ECD terukur yang dinilai: 7–20 ppg, tidak beku, pompa hidup."""
    e = df["ecd"] if "ecd" in df else pd.Series(np.nan, index=df.index)
    stale = df["ecd_stale"].fillna(False).astype(bool) if "ecd_stale" in df else fc.stale_ecd_mask(df).fillna(False).astype(bool)
    return e.where(e.between(7, 20) & ~stale & (df["flow_in"] > get_settings().flow_min_gpm))


def errors(t_cut: pd.Timestamp, pred: pd.Series, y: pd.Series, last: float, horizon_h: float, step_s: float = 30.0) -> pd.DataFrame:
    """Pasangan (lead menit, terukur, ramalan, ECD tetap) pada jam-jam bacaan PWD valid sesudah T."""
    y = y[(y.index > t_cut) & (y.index <= t_cut + pd.Timedelta(hours=horizon_h))].dropna()
    if y.empty or pred.empty:
        return pd.DataFrame(columns=["lead", "y", "p", "persist"])
    p = pred.reindex(y.index, method="nearest", tolerance=pd.Timedelta(seconds=step_s))
    ok = p.notna()
    return pd.DataFrame({"lead": (y.index[ok] - t_cut).total_seconds() / 60, "y": y[ok].to_numpy(), "p": p[ok].to_numpy(),
                         "persist": last})


def snapshot_compare(series: dict, t_cut: pd.Timestamp, y: pd.Series, last: float | None, tol: float = TOL) -> dict:
    """Klien 20 Des (laporan kantor tiap 2 jam): satu snapshot forecast lawan PWD aktual sepanjang seluruh ramalan
    (tidak dibatasi horizon validasi). Kurva ramalan, PWD valid (1 jam sebelum jam mulai sampai data terakhir), ringkasan,
    dan tabel per jam sesudah jam mulai (rata-rata terukur / ramalan, selisih, MAE, % dalam ±tol, MAE ECD tetap)."""
    pred = pd.Series((series or {}).get("ecd") or [], index=pd.to_datetime((series or {}).get("t") or [], utc=True), dtype=float)
    act = y[y.index >= t_cut - pd.Timedelta(hours=1)].dropna()
    out = {"forecast": {"t": [x.isoformat() for x in pred.index], "ecd": [None if pd.isna(v) else round(float(v), 3) for v in pred]},
           "actual": {"t": [x.isoformat() for x in act.index], "ecd": [round(float(v), 3) for v in act]},
           "last": None if last is None else round(float(last), 3), "summary": None, "hourly": [],
           "pred_end": pred.index.max().isoformat() if len(pred) else None}
    # klien 24 Des: pita keyakinan P10–P90 empiris (fc.BAND_*) di sekitar ramalan tersimpan, dan PWD di luar pita
    lo, hi = fc.band_offsets((pred.index - t_cut).total_seconds().to_numpy(float) / 3600)
    out["forecast"]["p10"] = [None if pd.isna(v) else round(float(v), 3) for v in pred + lo]
    out["forecast"]["p90"] = [None if pd.isna(v) else round(float(v), 3) for v in pred + hi]
    out["band"], out["outside"], out["anomalies"] = fc.BAND_INFO, {"t": [], "ecd": [], "side": []}, []
    if last is None or pred.dropna().empty:
        return out
    ob = outside_band(t_cut, pred.dropna(), y)
    out["outside"] = {"t": [x.isoformat() for x in ob.index[ob["side"] != ""]], "ecd": [round(float(v), 3) for v in ob.loc[ob["side"] != "", "y"]],
                      "side": list(ob.loc[ob["side"] != "", "side"])}
    out["anomalies"] = band_runs(ob)
    h = (pred.index.max() - t_cut).total_seconds() / 3600 + 0.01
    e = errors(t_cut, pred.dropna(), y, last, h)
    if e.empty:
        return out
    d, dp = e["p"] - e["y"], e["persist"] - e["y"]
    out["summary"] = {"n": int(len(e)), "covered_min": round(float(e["lead"].max())), "mae": round(float(d.abs().mean()), 3),
                      "bias": round(float(d.mean()), 3), "max_abs": round(float(d.abs().max()), 3),
                      "within": round(float((d.abs() <= tol + 1e-9).mean()), 3), "mae_persist": round(float(dp.abs().mean()), 3),
                      "in_band": round(float((ob["side"] == "").mean()), 3) if len(ob) else None}
    for k, g in e.groupby(np.ceil(e["lead"] / 60).clip(lower=1).astype(int)):
        dd, dq = g["p"] - g["y"], g["persist"] - g["y"]
        out["hourly"].append({"h": int(k), "n": int(len(g)), "y": round(float(g["y"].mean()), 2), "p": round(float(g["p"].mean()), 2),
                              "diff": round(float(dd.mean()), 2), "mae": round(float(dd.abs().mean()), 3),
                              "within": round(float((dd.abs() <= tol + 1e-9).mean()), 3), "mae_persist": round(float(dq.abs().mean()), 3)})
    return out


def outside_band(t_cut: pd.Timestamp, pred: pd.Series, y: pd.Series, step_s: float = 30.0) -> pd.DataFrame:
    """PWD valid sesudah T sampai akhir ramalan, dengan pita P10–P90 di jam bacaannya. side: "above" = di atas P90
    (ECD naik lebih dari biasanya: cutting menumpuk / pack-off / MW naik), "below" = di bawah P10, "" = di dalam pita;
    dev = jarak ke tepi pita (ppg, ≥ 0)."""
    y = y[(y.index > t_cut) & (y.index <= pred.index.max() + pd.Timedelta(seconds=step_s))].dropna()
    if y.empty or pred.empty:
        return pd.DataFrame(columns=["y", "p", "p10", "p90", "side", "dev"])
    p = pred.reindex(y.index, method="nearest", tolerance=pd.Timedelta(seconds=step_s))
    ok = p.notna()
    y, p = y[ok], p[ok]
    lo, hi = fc.band_offsets((y.index - t_cut).total_seconds().to_numpy(float) / 3600)
    p10, p90 = p.to_numpy() + lo, p.to_numpy() + hi
    yv = y.to_numpy()
    side = np.where(yv > p90 + 1e-9, "above", np.where(yv < p10 - 1e-9, "below", ""))
    dev = np.where(side == "above", yv - p90, np.where(side == "below", p10 - yv, 0.0))
    return pd.DataFrame({"y": yv, "p": p.to_numpy(), "p10": p10, "p90": p90, "side": side, "dev": dev}, index=y.index)


def band_runs(ob: pd.DataFrame, gap_min: float = 5.0, min_n: int = 3, max_runs: int = 20) -> list[dict]:
    """Periode PWD di luar pita: titik berurutan dengan sisi sama, jeda ≤ `gap_min` menit, minimal `min_n` titik
    (satu-dua bacaan keluar pita = noise PWD)."""
    x = ob[ob["side"] != ""] if len(ob) else ob
    if x.empty:
        return []
    new = (x["side"] != x["side"].shift()) | (x.index.to_series().diff().dt.total_seconds() > gap_min * 60)
    out = []
    for _, g in x.groupby(new.cumsum()):
        if len(g) < min_n:
            continue
        out.append({"t0": g.index[0].isoformat(), "t1": g.index[-1].isoformat(), "side": g["side"].iat[0], "n": int(len(g)),
                    "minutes": round((g.index[-1] - g.index[0]).total_seconds() / 60, 1), "max_dev": round(float(g["dev"].max()), 2),
                    "y_ext": round(float(g["y"].max() if g["side"].iat[0] == "above" else g["y"].min()), 2)})
    out.sort(key=lambda r: -r["max_dev"])
    return sorted(out[:max_runs], key=lambda r: r["t0"])


def metrics(e: pd.DataFrame, tol: float = TOL) -> list[dict]:
    """MAE, RMSE, bias, R², % dalam ±tol (dan ±0,05 / ±0,1 / ±0,2) per bin horizon, dan pembanding ECD tetap."""
    out = []
    for a, b in BINS:
        x = e[(e["lead"] > a) & (e["lead"] <= b)]
        row = {"bin": BIN_LABEL[(a, b)], "to_min": b, "n": int(len(x)), "n_cut": int(x["cut"].nunique()) if "cut" in x and len(x) else 0}
        if len(x) >= 5:
            d, dp = x["p"] - x["y"], x["persist"] - x["y"]
            sst = float(((x["y"] - x["y"].mean()) ** 2).sum())
            row.update(mae=round(float(d.abs().mean()), 3), rmse=round(float(np.sqrt((d ** 2).mean())), 3), bias=round(float(d.mean()), 3),
                       r2=round(1 - float((d ** 2).sum()) / sst, 3) if sst > 1e-9 else None,
                       within=round(float((d.abs() <= tol + 1e-9).mean()), 3),
                       mae_persist=round(float(dp.abs().mean()), 3), within_persist=round(float((dp.abs() <= tol + 1e-9).mean()), 3),
                       within_t={f"{t:g}": round(float((d.abs() <= t + 1e-9).mean()), 3) for t in TOLS},
                       within_t_persist={f"{t:g}": round(float((dp.abs() <= t + 1e-9).mean()), 3) for t in TOLS})
        out.append(row)
    return out


def reliable_horizon(rows: list[dict], beat: bool = False, target: float = TARGET) -> int:
    """Menit horizon terpanjang (berurutan dari awal) dengan ≥ TARGET dalam ±0,2 ppg (beat=True: juga MAE < ECD tetap);
    0 = tidak ada. ECD yang sangat stabil membuat "ECD tetap" hampir sempurna, jadi kedua ukuran ditampilkan terpisah."""
    h = 0
    for r in rows:
        if r.get("mae") is None or r["within"] < target or (beat and r["mae"] >= r["mae_persist"]):
            break
        h = r["to_min"]
    return h


def cut_times(df: pd.DataFrame, y: pd.Series, step_h: float, horizon_h: float, warm_h: float = 12.0) -> list[pd.Timestamp]:
    """Jam potong tiap `step_h`: pompa hidup di T, PWD valid ≥ 5 titik di 30 mnt sebelum T, dan ≥ 20 titik PWD valid
    dalam horizon sesudah T; minimal `warm_h` jam riwayat."""
    if df.empty:
        return []
    fmin = get_settings().flow_min_gpm
    t = df.index[0] + pd.Timedelta(hours=warm_h)
    end = df.index[-1] - pd.Timedelta(minutes=30)
    out = []
    yv = y.dropna()
    while t <= end:
        i = df.index.searchsorted(t, side="right") - 1
        if i >= 0 and df["flow_in"].iloc[i] > fmin:
            before = yv[(yv.index > t - pd.Timedelta(minutes=30)) & (yv.index <= t)]
            after = yv[(yv.index > t) & (yv.index <= t + pd.Timedelta(hours=horizon_h))]
            if len(before) >= 5 and len(after) >= 20:
                out.append(df.index[i])
        t += pd.Timedelta(hours=step_h)
    return out


def rolling(df: pd.DataFrame, predict, survey: pd.DataFrame | None, cfg_for, step_h: float = 1.0, horizon_h: float = 4.0,
            max_cuts: int = 400, warm_h: float = 12.0) -> dict:
    """Uji bergulir; `cfg_for(hist, t)` → (cfg, shoe) seperti forecast di halaman (section, string, PV/YP)."""
    y = valid_pwd(df)
    cuts = cut_times(df, y, step_h, horizon_h, warm_h)
    if len(cuts) > max_cuts:                                     # rentang sangat panjang: sampel merata
        cuts = [cuts[int(i)] for i in np.linspace(0, len(cuts) - 1, max_cuts)]
    errs = {"model": [], "actual": [], "hold": []}
    per_cut, skipped = [], 0
    for t in cuts:
        hist = df[(df.index <= t) & (df.index > t - pd.Timedelta(hours=72))]
        act = df[(df.index > t) & (df.index <= t + pd.Timedelta(hours=horizon_h))]
        last = float(y[y.index <= t].dropna().iloc[-1])
        try:
            cfg, shoe = cfg_for(hist, t)
            ref = fc.reference(hist, predict, {**fc.DEFAULT_CFG, **cfg})
        except (ValueError, KeyError, IndexError):
            skipped += 1
            continue
        cs = fc.connection_stats(hist)
        if cs:
            cfg = {**cfg, "every_ft": cs["every_ft"], "off_min": cs["off_min"]}
        plans = {"actual": fc.plan_from_actual(act), "hold": [{"op": "drill" if ref.rop > 0 else "circ", "hours": horizon_h}]}
        row = {"t": t.isoformat(), "last": round(last, 2), "hole_md": round(ref.hole_md, 0) if np.isfinite(ref.hole_md) else None}
        if predict is not None and len(act):
            X = act[fc.FEATURES].fillna(pd.Series(ref.x))
            pm = pd.Series(predict(X), index=act.index) + ref.bias
            pm = pm.rolling("150s", min_periods=1).median()
            e = errors(t, pm, y, last, horizon_h)
            if not e.empty:
                errs["model"].append(e.assign(cut=len(per_cut)))
                row["model"] = round(float((e["p"] - e["y"]).abs().mean()), 3)
        for sc, plan in plans.items():
            try:
                res = fc.forecast(hist, plan, predict, survey, None, shoe, None, dict(cfg), connections=True, both=False, ref=ref)
            except (ValueError, KeyError, IndexError):
                continue
            e = errors(t, res["timeline"]["ecd_circ_all"], y, last, horizon_h)
            if e.empty:
                continue
            errs[sc].append(e.assign(cut=len(per_cut)))
            row[sc] = round(float((e["p"] - e["y"]).abs().mean()), 3)
        ya = y[(y.index > t) & (y.index <= t + pd.Timedelta(hours=horizon_h))].dropna()
        row["persist"] = round(float((ya - last).abs().mean()), 3) if len(ya) else None
        # deviasi parameter: flow / RPM acuan (hold) vs median aktual sesudah T
        pw = act[act["flow_in"] > get_settings().flow_min_gpm]
        if len(pw):
            row["d_flow"] = round(float(pw["flow_in"].median() - ref.flow), 0)
            row["d_rpm"] = round(float(pw["rpm"].median() - ref.rpm), 0) if "rpm" in pw and pw["rpm"].notna().any() else None
        per_cut.append(row)
    out = {"n_cuts": len(per_cut), "skipped": skipped, "step_h": step_h, "horizon_h": horizon_h, "cuts": per_cut, "scenarios": {}}
    for sc, lst in errs.items():
        e = pd.concat(lst, ignore_index=True) if lst else pd.DataFrame(columns=["lead", "y", "p", "persist", "cut"])
        out["scenarios"][sc] = {**summarize(e), "_e": e}
    return out


def summarize(e: pd.DataFrame, tol: float = TOL, target: float = TARGET) -> dict:
    rows = metrics(e, tol)
    return {"rows": rows, "reliable_min": reliable_horizon(rows, False, target), "beat_min": reliable_horizon(rows, True, target)}


def combine(parts: list[pd.DataFrame], tol: float = TOL, target: float = TARGET) -> dict:
    """Gabungan beberapa sumur (pasangan error digabung, bukan rata-rata metrik)."""
    e = pd.concat([p for p in parts if p is not None and len(p)], ignore_index=True) if any(p is not None and len(p) for p in parts) else \
        pd.DataFrame(columns=["lead", "y", "p", "persist", "cut"])
    return summarize(e, tol, target)


def score_snapshot(series: dict, t_cut: pd.Timestamp, y: pd.Series, last: float | None, horizon_h: float) -> dict | None:
    """Nilai satu snapshot forecast pengguna dengan PWD aktual (None bila belum ada PWD sesudah T)."""
    if not series or not series.get("t"):
        return None
    pred = pd.Series(series["ecd"], index=pd.to_datetime(series["t"], utc=True), dtype=float).dropna()
    if last is None:
        return None
    e = errors(t_cut, pred, y, last, horizon_h)
    if len(e) < 5:
        return None
    covered = float(e["lead"].max()) if len(e) else 0.0
    return {"rows": metrics(e.assign(cut=0)), "covered_min": round(covered), "n": int(len(e)),
            "mae": round(float((e["p"] - e["y"]).abs().mean()), 3), "mae_persist": round(float((e["persist"] - e["y"]).abs().mean()), 3),
            "_e": e}
