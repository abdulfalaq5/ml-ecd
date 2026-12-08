"""Simulasi PWD blackout (P10, disetujui klien 29 Nov 2026) + uji metrik ECD ⓥ.

Pertanyaan yang dijawab: "seandainya PWD mati / tidak terkirim di jendela ini, seberapa akurat ECD ⓥ saja?"

  * TIDAK mengubah data. ECD terukur di jendela blackout hanya disembunyikan di memori, lalu dihitung ulang persis
    seperti produksi (predict_frame): kalibrasi ke PWD membeku pada label terakhir sebelum blackout dan meluruh
    (CAL_TAU_H). Parameter permukaan tetap dipakai apa adanya.
  * ECD terukur asli di jendela itu = kunci jawaban. Metrik ala laporan T&D (aktual vs model + statistik):
    MAE, RMSE, bias, maks |error|, P50/P90/P95, R², % dalam toleransi, cakupan interval prediksi, dibanding pembanding
    sederhana (model mentah tanpa kalibrasi, ECD = MW) dan ECD ⓥ normal (dengan PWD) sebagai acuan.
  * simulate(): satu jendela (manual / sekitar event) + grafik + deteksi dengan vs tanpa PWD + kesesuaian alert margin.
  * sweep():    uji massal, blackout dimulai tiap `step_h` jam sepanjang periode; error dikelompokkan per lama blackout
                → "berapa lama ECD ⓥ masih bisa dipercaya setelah PWD hilang" (batas andal = P90 |error| ≤ toleransi).

Error = ECD ⓥ − ECD terukur (positif = ECD ⓥ lebih tinggi). Titik dinilai = label valid (pompa hidup, ECD 7–20 ppg,
≥ MW − toleransi) dan bukan nilai beku pasca pompa mati, sama dengan aturan training (ml/pipeline.labeled)."""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..anomaly import detectors
from ..ml.pipeline import CAL_LOOKBACK_H, CAL_TAU_H, active_model, calibration_ewma, labeled, predict_frame
from ..models import MLModel, Well
from .alerts import thresholds
from .analysis import WARMUP, calc_bucket, detector_params, f
from .data import active_ppfg, load_mw, load_survey, load_time, time_range
from .features import STATES, add_features
from .margins import add_margins

BINS_MIN = [0, 15, 30, 60, 120, 240, 360, 720]          # kelompok lama blackout (menit); bin terakhir = > 720
TOLS = (0.1, 0.2, 0.3)
MAX_WINDOW_H = 48
MAX_SWEEP_DAYS = 31
MAX_SWEEP_WINDOWS = 400
MIN_WINDOW_N = 10                                        # titik berlabel minimum agar satu jendela sweep dihitung
METHODS = {"bo": "ECD ⓥ blackout (kalibrasi beku)", "raw": "Model mentah (tanpa kalibrasi PWD)",
           "mw": "ECD = MW (tanpa model)", "live": "ECD ⓥ normal (dengan PWD, acuan)"}


def _bin_label(i: int) -> str:
    a = BINS_MIN[i]
    if i + 1 >= len(BINS_MIN):
        return f"> {a // 60} jam"
    b = BINS_MIN[i + 1]
    fmt = lambda m: f"{m} mnt" if m < 60 else f"{m // 60} jam"   # noqa: E731
    return f"{fmt(a) if a else '0'}–{fmt(b)}"


def _bin(minutes: np.ndarray) -> np.ndarray:
    return np.searchsorted(BINS_MIN, minutes, side="right") - 1


def metrics(y, p, lo=None, hi=None, tol: float = 0.2) -> dict:
    """Statistik error p − y (ppg). lo/hi = interval prediksi (opsional) untuk cakupan."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    ok = np.isfinite(y) & np.isfinite(p)
    y, p = y[ok], p[ok]
    if not len(y):
        return {"n": 0}
    e = p - y
    ae = np.abs(e)
    ss = float(((y - y.mean()) ** 2).sum())
    out = {"n": int(len(y)), "mae": f(ae.mean(), 3), "rmse": f(np.sqrt((e ** 2).mean()), 3), "bias": f(e.mean(), 3),
           "max_abs": f(ae.max(), 3), "p50": f(np.quantile(ae, .5), 3), "p90": f(np.quantile(ae, .9), 3),
           "p95": f(np.quantile(ae, .95), 3), "r2": f(1 - (e ** 2).sum() / ss, 3) if ss > 1e-9 else None,
           "tol": tol, "within_tol_pct": f(100 * (ae <= tol + 1e-9).mean(), 1)}
    for t in TOLS:
        out[f"within_{int(round(t * 10))}_pct"] = f(100 * (ae <= t + 1e-9).mean(), 1)
    if lo is not None and hi is not None:
        lo, hi = np.asarray(lo, float)[ok], np.asarray(hi, float)[ok]
        m = np.isfinite(lo) & np.isfinite(hi)
        out["coverage_pct"] = f(100 * ((y >= lo) & (y <= hi))[m].mean(), 1) if m.any() else None
    return out


def _truth(df: pd.DataFrame) -> pd.Series:
    """True = titik ECD terukur yang dinilai (label valid & bukan nilai beku)."""
    m = pd.Series(False, index=df.index)
    m.loc[labeled(df).index] = True
    if "ecd_stale" in df:
        m &= ~df["ecd_stale"].fillna(False).astype(bool)
    return m


def _role(rec: MLModel, well: Well) -> str:
    if well.name in (rec.blind_wells or []):
        return "blind"
    return "train" if well.name in (rec.train_wells or []) else "tidak dipakai"


def _role_note(role: str) -> str | None:
    if role == "train":
        return ("Sumur ini ikut data training model aktif: akurasi cenderung lebih baik daripada di sumur baru. "
                "Uji paling jujur = sumur blind / sumur yang tidak dipakai training.")
    return None


def _level(margin: np.ndarray, th: dict) -> np.ndarray:
    """Level dari margin ke FG (FG − ECD): 0 NORMAL, 1 ADVISORY, 2 WARNING, 3 CRITICAL; NaN → -1."""
    lv = np.zeros(len(margin), int)
    lv[margin <= th["advisory_margin"]] = 1
    lv[margin <= th["warning_margin"]] = 2
    lv[margin <= th["critical_margin"]] = 3
    lv[~np.isfinite(margin)] = -1
    return lv


def _frame(db: Session, well: Well, a: pd.Timestamp, b: pd.Timestamp) -> tuple[pd.DataFrame, int]:
    cb = calc_bucket(a.to_pydatetime(), b.to_pydatetime())
    df = load_time(db, well.id, a - timedelta(hours=CAL_LOOKBACK_H) - WARMUP, b, bucket_s=cb)
    if df.empty:
        return df, cb
    return add_features(df, load_mw(db, well.id), load_survey(db, well.id), well.sections), cb


def ecd_range(db: Session, well_id: int) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    """Rentang waktu ECD terukur (7–20 ppg) sumur ini: default periode uji (ECD ⓥ hanya bisa dinilai di sini)."""
    r = db.execute(text("SELECT min(ts), max(ts) FROM ts_data WHERE well_id=:w AND ecd BETWEEN 7 AND 20"), {"w": well_id}).one()
    return (pd.Timestamp(r[0]) if r[0] else None), (pd.Timestamp(r[1]) if r[1] else None)


def _ts(x) -> pd.Timestamp:
    t = pd.Timestamp(x)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _dets(det: dict, a: pd.Timestamp, b: pd.Timestamp) -> list[dict]:
    out = []
    for d in det["detections"]:
        if a <= pd.Timestamp(d["start"]) <= b:
            out.append({k: d.get(k) for k in ("detector", "label", "level", "start", "end", "md", "state")})
    return out


def simulate(db: Session, well: Well, t0: datetime, t1: datetime, pre_min: int = 60, post_min: int = 60,
             tol: float = 0.2, model: MLModel | None = None, with_series: bool = True) -> dict:
    """Satu jendela blackout [t0, t1]. Grafik memuat pre_min sebelum dan post_min sesudah jendela."""
    lo, hi = time_range(db, well.id)
    if lo is None:
        raise ValueError("Sumur belum punya data waktu (Rec 01/02)")
    a, b = _ts(t0), _ts(t1)
    if b <= a:
        raise ValueError("Akhir blackout harus sesudah awal")
    if (b - a) > pd.Timedelta(hours=MAX_WINDOW_H):
        raise ValueError(f"Jendela blackout maksimum {MAX_WINDOW_H} jam (pakai Uji massal untuk periode panjang)")
    if b < pd.Timestamp(lo) or a > pd.Timestamp(hi):
        raise ValueError("Jendela blackout di luar rentang data sumur")
    rec = model or active_model(db)
    if rec is None:
        raise ValueError("Belum ada model ECD ⓥ aktif (Model ML)")
    v0, v1 = a - pd.Timedelta(minutes=pre_min), b + pd.Timedelta(minutes=post_min)
    df, cb = _frame(db, well, v0, v1)
    if df.empty:
        raise ValueError("Tidak ada data di jendela ini")
    win = (df.index >= a) & (df.index <= b)
    truth = _truth(df)
    live = predict_frame(rec, df)
    masked = df.copy()
    masked.loc[win, "ecd"] = np.nan
    bo = predict_frame(rec, masked)
    ver, ppfg = active_ppfg(db, well.id)
    bo = add_margins(bo, ppfg, well.shoe_md)
    live = add_margins(live, ppfg, well.shoe_md)
    params = detector_params(db)
    det_bo, det_live = detectors.run(bo, params), detectors.run(live, params)

    E = win & truth.to_numpy() & bo["ecd_pred"].notna().to_numpy()
    y = df["ecd"].to_numpy(float)
    ev = bo.loc[E]
    elapsed = ((ev.index - a).total_seconds() / 60).to_numpy()
    res: dict = {"well": well.name, "t0": a.isoformat(), "t1": b.isoformat(), "hours": f((b - a).total_seconds() / 3600, 2),
                 "view": [v0.isoformat(), v1.isoformat()], "calc_bucket_s": cb, "tol": tol,
                 "data_start": pd.Timestamp(lo).isoformat(), "data_end": pd.Timestamp(hi).isoformat(),
                 "model": {"id": rec.id, "name": f"ecd-{rec.algo} v{rec.version}", "status": rec.status,
                           "well_role": _role(rec, well)},
                 "ppfg": {"id": ver.id, "version": ver.version, "status": ver.status} if ver else None,
                 "methods": METHODS, "caveats": []}
    rn = _role_note(res["model"]["well_role"])
    if rn:
        res["caveats"].append(rn)

    # kalibrasi beku: label terakhir sebelum blackout
    before = df.index[(df.index < a) & truth.to_numpy()]
    res["last_label"] = before[-1].isoformat() if len(before) else None
    first = bo.loc[win & bo["cal_offset"].notna().to_numpy()]
    res["cal_offset_start"] = f(first["cal_offset"].iloc[0], 3) if len(first) else None
    if not len(before):
        res["caveats"].append("Tidak ada ECD terukur valid sebelum blackout (12 jam): ECD ⓥ berjalan tanpa kalibrasi sejak awal.")

    pumps_min = int(bo.loc[win, "state"].isin(["DRILL_ROT", "SLIDE", "REAM", "WASH", "CIRC"]).sum() * cb / 60)
    res.update({"window_minutes": int(win.sum() * cb / 60), "pump_minutes": pumps_min,
                "label_minutes": int(E.sum() * cb / 60)})
    if E.sum() < MIN_WINDOW_N:
        res["caveats"].append("ECD terukur valid di jendela ini terlalu sedikit untuk dinilai (pompa mati / PWD kosong / "
                              "nilai beku). Pilih jendela saat sirkulasi atau bor.")

    if E.any():
        yv = y[E]
        res["metrics"] = {
            "bo": metrics(yv, ev["ecd_pred"], ev["ecd_lo"], ev["ecd_hi"], tol),
            "raw": metrics(yv, ev["ecd_model"], tol=tol),
            "mw": metrics(yv, ev["mw"], tol=tol),
            "live": metrics(yv, live.loc[E, "ecd_pred"], live.loc[E, "ecd_lo"], live.loc[E, "ecd_hi"], tol),
        }
        bi = _bin(elapsed)
        rows = []
        for i in range(len(BINS_MIN)):
            m = bi == i
            if not m.any():
                continue
            rb = metrics(yv[m], ev["ecd_pred"].to_numpy()[m], tol=tol)
            rows.append({"bin": _bin_label(i), "from_min": BINS_MIN[i], **{k: rb.get(k) for k in ("n", "mae", "bias", "p90", "max_abs", "within_tol_pct")},
                         "mae_raw": metrics(yv[m], ev["ecd_model"].to_numpy()[m]).get("mae"),
                         "mae_mw": metrics(yv[m], ev["mw"].to_numpy()[m]).get("mae"),
                         "cal_offset_med": f(np.nanmedian(ev["cal_offset"].to_numpy()[m]), 3)})
        res["by_elapsed"] = rows
        st = []
        for s, g in ev.groupby("state"):
            ms = metrics(df.loc[g.index, "ecd"], g["ecd_pred"], tol=tol)
            st.append({"state": s, "operasi": STATES.get(s, s), "minutes": int(len(g) * cb / 60),
                       **{k: ms.get(k) for k in ("n", "mae", "bias", "p90", "max_abs")}})
        res["by_state"] = sorted(st, key=lambda r: -r["n"])
        im, ip = int(np.nanargmax(yv)), int(np.nanargmax(ev["ecd_pred"].to_numpy()))
        res["peak"] = {"measured": f(yv[im], 2), "measured_t": ev.index[im].isoformat(),
                       "virtual_at_measured_peak": f(ev["ecd_pred"].iloc[im], 2),
                       "virtual": f(ev["ecd_pred"].iloc[ip], 2), "virtual_t": ev.index[ip].isoformat(),
                       "dt_min": f((ev.index[ip] - ev.index[im]).total_seconds() / 60, 0)}
        if ver is not None and ev["fg_bit"].notna().any():
            th = thresholds(db)
            fg = ev["fg_bit"].to_numpy(float)
            lm, lv = _level(fg - yv, th), _level(fg - ev["ecd_pred"].to_numpy(float), th)
            ok = (lm >= 0) & (lv >= 0)
            am, av = lm[ok] >= 1, lv[ok] >= 1
            low = ev["lower_bit"].to_numpy(float)
            res["margin"] = {
                "min_up_measured": f(np.nanmin(fg - yv), 2), "min_up_virtual": f(np.nanmin(fg - ev["ecd_pred"].to_numpy(float)), 2),
                "min_low_measured": f(np.nanmin(yv - low), 2) if np.isfinite(low).any() else None,
                "min_low_virtual": f(np.nanmin(ev["ecd_pred"].to_numpy(float) - low), 2) if np.isfinite(low).any() else None,
                "n": int(ok.sum()), "level_agree_pct": f(100 * (lm[ok] == lv[ok]).mean(), 1) if ok.any() else None,
                "alert_both": int((am & av).sum()), "alert_missed": int((am & ~av).sum()),
                "alert_false": int((~am & av).sum()), "alert_none": int((~am & ~av).sum()),
                "alert_minutes_measured": int(am.sum() * cb / 60), "alert_minutes_virtual": int(av.sum() * cb / 60),
                "thresholds": {k: th[k] for k in ("advisory_margin", "warning_margin", "critical_margin")}}
    else:
        res["metrics"] = {k: {"n": 0} for k in METHODS}
        res["by_elapsed"], res["by_state"] = [], []

    res["detections_with_pwd"] = _dets(det_live, a, b)
    res["detections_blackout"] = _dets(det_bo, a, b)
    if with_series:
        view = bo[(bo.index >= v0) & (bo.index <= v1)]
        step = max(1, int(np.ceil(len(view) / 3000)))
        view = view.iloc[::step]
        meas = df.loc[view.index, "ecd"]
        hidden = meas.where((view.index >= a) & (view.index <= b))
        err = (view["ecd_pred"] - meas).where(truth.loc[view.index] & (view.index >= a) & (view.index <= b))
        def L(s, nd=3):
            return [None if pd.isna(x) else round(float(x), nd) for x in s]
        res["series"] = {"t": [t.isoformat() for t in view.index], "ecd": L(meas.where((view.index < a) | (view.index > b))),
                         "ecd_hidden": L(hidden), "ecd_pred": L(view["ecd_pred"]), "ecd_lo": L(view["ecd_lo"]),
                         "ecd_hi": L(view["ecd_hi"]), "ecd_live": L(live.loc[view.index, "ecd_pred"]),
                         "ecd_model": L(view["ecd_model"]), "mw": L(view["mw"]), "fg_bit": L(view["fg_bit"]),
                         "lower_bit": L(view["lower_bit"]), "cal_offset": L(view["cal_offset"]), "err": L(err),
                         "flow_in": L(view["flow_in"], 0), "spp": L(view["spp"], 0), "state": view["state"].tolist()}
        res["frame"] = view.assign(ecd_measured=meas, ecd_live=live.loc[view.index, "ecd_pred"], error=err,
                                   in_blackout=(view.index >= a) & (view.index <= b))
    return res


def sweep_core(df: pd.DataFrame, pr: pd.DataFrame, starts: pd.DatetimeIndex, L: pd.Timedelta, tol: float) -> dict:
    """Inti uji massal tanpa database. df = frame ber-fitur (ada ecd), pr = predict_frame(df, calibrate=False).
    Per awal blackout s: offset = EWMA label terakhir < s, meluruh exp(−umur/CAL_TAU_H), nol bila ukuran lubang beda —
    identik dengan calibration_offset pada frame yang ECD-nya dikosongkan di [s, s+L]."""
    pred, raw = pr["ecd_pred"].to_numpy(float), pr["ecd_model"].to_numpy(float)
    y, mw = df["ecd"].to_numpy(float), pr["mw"].to_numpy(float)
    truth = (_truth(df) & pr["ecd_pred"].notna()).to_numpy()
    ew = calibration_ewma(df, pr["ecd_pred"])
    tt, ti = (ew.index.asi8, ew.to_numpy()) if ew is not None else (np.array([], "int64"), np.array([]))
    hs = df["hole_size"].to_numpy(float) if "hole_size" in df else np.full(len(df), np.nan)
    lab_pos = df.index.get_indexer(ew.index) if ew is not None else np.array([], int)
    idx = df.index.asi8
    E, R, M, EL, W = [], [], [], [], []
    windows, skipped = [], {"tanpa_label": 0, "tanpa_kalibrasi": 0}
    for wi, s in enumerate(starts):
        i0, i1 = np.searchsorted(idx, s.value, "left"), np.searchsorted(idx, (s + L).value, "right")
        sl = slice(i0, i1)
        m = truth[sl]
        if m.sum() < MIN_WINDOW_N:
            skipped["tanpa_label"] += 1
            continue
        k = np.searchsorted(tt, s.value, "left") - 1
        if k < 0:
            skipped["tanpa_kalibrasi"] += 1
            continue
        tw = idx[sl][m]
        age_h = (tw - tt[k]) / 3.6e12
        hl, hn = hs[lab_pos[k]], hs[sl][m]
        same = (hl == hn) | np.isnan(hl) | np.isnan(hn)
        off = np.where(same, ti[k] * np.exp(-age_h / CAL_TAU_H), 0.0)
        p = pred[sl][m] + off
        yy = y[sl][m]
        e = p - yy
        E.append(e); R.append(raw[sl][m] - yy); M.append(mw[sl][m] - yy)
        EL.append((tw - s.value) / 6e10); W.append(np.full(len(e), wi))
        mm = metrics(yy, p, tol=tol)
        j = min(i0, len(df) - 1)
        windows.append({"start": s.isoformat(), "end": (s + L).isoformat(), "n": mm["n"], "mae": mm["mae"], "bias": mm["bias"],
                        "p90": mm["p90"], "max_abs": mm["max_abs"], "within_tol_pct": mm["within_tol_pct"],
                        "cal_offset": f(ti[k], 3), "label_age_min": f((s.value - tt[k]) / 6e10, 0),
                        "md": f(df["hole_depth"].iloc[j], 0) if "hole_depth" in df else None,
                        "hole_size": f(hs[j], 3), "state": df["state"].iloc[j]})
    cat = (lambda x: np.concatenate(x) if x else np.array([]))
    return {"windows": windows, "skipped": skipped, "err": cat(E), "err_raw": cat(R), "err_mw": cat(M),
            "elapsed_min": cat(EL), "window": cat(W)}


def aggregate(core: dict, tol: float, length_h: float) -> dict:
    """Metrik keseluruhan, per lama blackout, dan batas andal dari hasil sweep_core."""
    e, r, mwe, el, w = core["err"], core["err_raw"], core["err_mw"], core["elapsed_min"], core["window"]
    z = np.zeros_like(e)
    out = {"overall": {"bo": metrics(z, e, tol=tol), "raw": metrics(z, r, tol=tol), "mw": metrics(z, mwe, tol=tol)}}
    bi = _bin(el)
    rows = []
    for i in range(len(BINS_MIN)):
        m = bi == i
        if not m.any():
            continue
        mb = metrics(z[m], e[m], tol=tol)
        rows.append({"bin": _bin_label(i), "from_min": BINS_MIN[i],
                     "to_min": BINS_MIN[i + 1] if i + 1 < len(BINS_MIN) else None, "n_windows": int(len(np.unique(w[m]))),
                     **{k: mb.get(k) for k in ("n", "mae", "bias", "p50", "p90", "p95", "max_abs", "within_tol_pct")},
                     "mae_raw": metrics(z[m], r[m]).get("mae"), "mae_mw": metrics(z[m], mwe[m]).get("mae")})
    out["by_elapsed"] = rows
    # batas andal: bin berurutan dari awal blackout dengan P90 |error| ≤ toleransi
    hz = 0
    for rw in rows:
        if rw["p90"] is not None and rw["p90"] <= tol and rw["to_min"] is not None and rw["from_min"] == hz:
            hz = rw["to_min"]
        else:
            break
    out["horizon_min"] = min(hz, int(length_h * 60))
    return out


def sweep(db: Session, well: Well, t0: datetime | None = None, t1: datetime | None = None, length_h: float = 6.0,
          step_h: float = 2.0, tol: float = 0.2, model: MLModel | None = None) -> dict:
    """Uji massal: blackout sepanjang length_h dimulai tiap step_h jam di [t0, t1]. Ekuivalen dengan simulate() per
    jendela (offset kalibrasi = EWMA label terakhir sebelum awal blackout, meluruh CAL_TAU_H, nol bila ukuran lubang
    berubah) tetapi dihitung sekali untuk seluruh periode."""
    lo, hi = time_range(db, well.id)
    if lo is None:
        raise ValueError("Sumur belum punya data waktu (Rec 01/02)")
    rec = model or active_model(db)
    if rec is None:
        raise ValueError("Belum ada model ECD ⓥ aktif (Model ML)")
    if not (0.25 <= length_h <= MAX_WINDOW_H):
        raise ValueError(f"Lama blackout 0,25–{MAX_WINDOW_H} jam")
    if not (0.25 <= step_h <= 48):
        raise ValueError("Jarak antar-awal blackout 0,25–48 jam")
    e0, e1 = ecd_range(db, well.id)
    if not t0 and not t1 and e1 is None:
        raise ValueError("Sumur ini tidak punya ECD terukur (PWD): tidak ada kunci jawaban untuk uji blackout")
    b = min(_ts(t1), pd.Timestamp(hi)) if t1 else (e1 if not t0 else pd.Timestamp(hi))
    a = max(_ts(t0), pd.Timestamp(lo)) if t0 else max(e0 if e0 is not None else pd.Timestamp(lo), b - pd.Timedelta(days=7))
    if b <= a:
        raise ValueError("Periode uji kosong")
    if (b - a) > pd.Timedelta(days=MAX_SWEEP_DAYS):
        raise ValueError(f"Periode uji massal maksimum {MAX_SWEEP_DAYS} hari")
    L = pd.Timedelta(hours=length_h)
    df, cb = _frame(db, well, a, b + L)
    if df.empty:
        raise ValueError("Tidak ada data di periode ini")
    pr = predict_frame(rec, df, calibrate=False)            # ecd_pred = model ter-smoothing, belum dikalibrasi
    starts = pd.date_range(a, b, freq=pd.Timedelta(hours=step_h))
    if len(starts) > MAX_SWEEP_WINDOWS:
        raise ValueError(f"Terlalu banyak jendela ({len(starts)}); perbesar jarak antar-awal (maks {MAX_SWEEP_WINDOWS})")
    core = sweep_core(df, pr, starts, L, tol)
    windows = core["windows"]
    out = {"well": well.name, "t0": a.isoformat(), "t1": b.isoformat(), "length_h": length_h, "step_h": step_h, "tol": tol,
           "calc_bucket_s": cb, "n_starts": len(starts), "n_windows": len(windows), "skipped": core["skipped"],
           "model": {"id": rec.id, "name": f"ecd-{rec.algo} v{rec.version}", "status": rec.status, "well_role": _role(rec, well)},
           "methods": {k: METHODS[k] for k in ("bo", "raw", "mw")}, "windows": windows, "caveats": []}
    rn = _role_note(out["model"]["well_role"])
    if rn:
        out["caveats"].append(rn)
    if not windows:
        out.update({"overall": {k: {"n": 0} for k in out["methods"]}, "by_elapsed": [], "horizon_min": None})
        out["caveats"].append("Tidak ada jendela yang bisa dinilai: periode ini tanpa ECD terukur valid saat pompa hidup.")
        return out
    out.update(aggregate(core, tol, length_h))
    if out["overall"]["bo"].get("bias") is not None and abs(out["overall"]["bo"]["bias"]) > tol / 2:
        out["caveats"].append(f"Bias rata-rata {out['overall']['bo']['bias']:+.2f} ppg: ECD ⓥ cenderung "
                              f"{'lebih tinggi' if out['overall']['bo']['bias'] > 0 else 'lebih rendah'} dari terukur di sumur ini.")
    return out
