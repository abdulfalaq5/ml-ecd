"""Uji regresi ECD prediksi vs ECD terukur (klien 10 Des: "seperti T&D: hasil prediksi dibandingkan ECD terukur, R²").

Per sumur & periode, pada titik ECD terukur yang valid (pompa hidup, label sama seperti training, bukan nilai beku):
  * ECD ⓥ model murni   — keluaran model tanpa kalibrasi ke PWD (uji kemampuan model sebenarnya);
  * ECD ⓥ live          — yang tampil di Live Monitor (model + kalibrasi offset ke PWD terakhir).
Metrik: R² (1 − SSE/SST), r² korelasi + garis regresi terukur = a·prediksi + b, MAE, RMSE, bias, P90, % dalam ±0,1/0,2/0,3
ppg. Dipecah per state operasi, per hari (WIB), dan per interval kedalaman bit. Sampel scatter & tren untuk grafik.
R² bisa rendah walau MAE kecil bila ECD hampir konstan di periode itu (variasi kecil): baca bersama MAE dan bias.
"""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from ..ml.pipeline import active_model, predict_frame
from ..models import MLModel, Well
from .analysis import f
from .blackout import _frame, _truth, ecd_range, metrics
from .data import time_range

MAX_DAYS = 14
GLITCH_PPG = 3.0
DEPTH_BIN_FT = 500
N_SCATTER = 2000
N_SERIES = 1500
METHODS = {"model": "ECD ⓥ model murni (tanpa kalibrasi PWD)", "live": "ECD ⓥ live (model + kalibrasi PWD, seperti Live Monitor)"}


def _fit(y: np.ndarray, p: np.ndarray) -> dict:
    if len(y) < 3 or np.std(p) < 1e-9:
        return {"slope": None, "intercept": None, "r2_corr": None}
    a, b = np.polyfit(p, y, 1)
    r = np.corrcoef(p, y)[0, 1]
    return {"slope": f(a, 3), "intercept": f(b, 3), "r2_corr": f(r * r, 3)}


def run(db: Session, well: Well, t0: datetime | None, t1: datetime | None, tol: float = 0.2, rec: MLModel | None = None) -> dict:
    lo, hi = time_range(db, well.id)
    if lo is None:
        raise ValueError("Sumur belum punya data waktu (Rec 01/02)")
    if not t0 and not t1:       # default: 3 hari terakhir yang punya ECD terukur (Rec 02 bisa berhenti lebih awal)
        _e0, e1 = ecd_range(db, well.id)
        hi = e1 or hi
    b = pd.Timestamp(min(pd.Timestamp(t1), pd.Timestamp(hi)) if t1 else hi)
    a = pd.Timestamp(max(pd.Timestamp(t0), pd.Timestamp(lo)) if t0 else max(b - pd.Timedelta(days=3), pd.Timestamp(lo)))
    if b <= a:
        raise ValueError("Periode di luar rentang data sumur")
    if b - a > pd.Timedelta(days=MAX_DAYS):
        raise ValueError(f"Periode maksimal {MAX_DAYS} hari")
    rec = rec or active_model(db)
    if rec is None:
        raise ValueError("Belum ada model ECD ⓥ aktif (Model ML)")
    df, cb = _frame(db, well, a, b)
    if df.empty:
        raise ValueError("Tidak ada data di periode ini")
    raw = predict_frame(rec, df, calibrate=False, smooth=True)
    live = predict_frame(rec, df)
    keep = (df.index >= a) & (df.index <= b)
    truth = _truth(df) & keep
    # glitch sensor: ECD terukur jauh di atas MW (mis. 18,98 ppg dengan MW 9,3) tidak dinilai
    glitch = truth & (df["ecd"] > df["mw"] + GLITCH_PPG) if "mw" in df else truth & False
    truth &= ~glitch
    m = truth & raw["ecd_model"].notna() & live["ecd_pred"].notna()
    out = {"model": f"ecd-{rec.algo} v{rec.version} ({rec.status})", "t0": a.isoformat(), "t1": b.isoformat(), "tol": tol,
           "bucket_s": cb, "n_points": int(m.sum()), "n_glitch": int(glitch.sum()), "methods": METHODS}
    if m.sum() < 10:
        out.update({"empty": True, "message": "Kurang dari 10 titik ECD terukur valid (pompa hidup) di periode ini: tidak bisa diuji."})
        return out
    y = df.loc[m, "ecd"].to_numpy(float)
    pr = raw.loc[m, "ecd_model"].to_numpy(float)
    pl = live.loc[m, "ecd_pred"].to_numpy(float)
    res = {"model": {**metrics(y, pr, tol=tol), **_fit(y, pr)},
           "live": {**metrics(y, pl, tol=tol), **_fit(y, pl)}}
    out["metrics"] = res
    out["metrics_table"] = [{"metode": METHODS[k], **v} for k, v in res.items()]
    out["y_std"] = f(float(np.std(y)), 3)
    out["y_range"] = [f(float(y.min()), 2), f(float(y.max()), 2)]

    sel = df.loc[m]
    st = sel["state"].astype(str)
    out["by_state"] = [{"state": s, **{k: v for k, v in metrics(y[(st == s).to_numpy()], pr[(st == s).to_numpy()], tol=tol).items() if k in ("n", "mae", "bias", "rmse", "r2", "within_tol_pct")}}
                       for s in st.value_counts().index]
    day = sel.index.tz_convert("Asia/Jakarta").strftime("%Y-%m-%d")
    out["by_day"] = [{"hari": d, **{k: v for k, v in metrics(y[day == d], pr[day == d], tol=tol).items() if k in ("n", "mae", "bias", "rmse", "r2", "within_tol_pct")},
                      "mae_live": metrics(y[day == d], pl[day == d], tol=tol).get("mae")} for d in sorted(set(day))]
    if "bit_depth" in sel:
        dep = (np.floor(sel["bit_depth"].to_numpy(float) / DEPTH_BIN_FT) * DEPTH_BIN_FT)
        out["by_depth"] = [{"md_dari": int(d), "md_sampai": int(d + DEPTH_BIN_FT),
                            **{k: v for k, v in metrics(y[dep == d], pr[dep == d], tol=tol).items() if k in ("n", "mae", "bias", "rmse", "r2", "within_tol_pct")}}
                           for d in sorted(set(dep[np.isfinite(dep)]))]
    k = max(1, len(y) // N_SCATTER)
    out["scatter"] = [[round(float(pr[i]), 3), round(float(y[i]), 3), round(float(pl[i]), 3)] for i in range(0, len(y), k)]
    view = df.loc[keep]
    step = max(1, len(view) // N_SERIES)
    v = view.iloc[::step]
    out["series"] = {"t": [x.isoformat() for x in v.index], "ecd": [f(x, 3) for x in v["ecd"].where(truth.loc[v.index])],
                     "model": [f(x, 3) for x in raw.loc[v.index, "ecd_model"]], "live": [f(x, 3) for x in live.loc[v.index, "ecd_pred"]],
                     "mw": [f(x, 2) for x in v["mw"]] if "mw" in v else None}
    frame = pd.DataFrame({"state": df["state"], "bit_depth": df.get("bit_depth"), "hole_depth": df.get("hole_depth"),
                          "flow_in": df.get("flow_in"), "mw": df.get("mw"), "ecd_measured": df["ecd"].where(truth),
                          "ecd_model": raw["ecd_model"], "ecd_live": live["ecd_pred"]}).loc[keep]
    frame["error"] = frame["ecd_model"] - frame["ecd_measured"]
    out["_frame"] = frame
    return out
