"""Dataset, training & inferensi nowcast ECD (docs Bab 5.5–5.7, 7).

- Label: ECD terukur Rec 02 (7–20 ppg), pompa hidup. Tanpa label -> hanya inferensi (ECD ⓥ).
- Validasi grouped per sumur: leave-one-well-out (diagnostik) + sumur blind tetap (laporan).
- Eksperimen: A baseline (MW-only, persistence), B RF, C XGBoost, D LightGBM. E LSTM & F hybrid: belum (butuh
  data time-series stabil & baseline hidraulik A14).
"""
from __future__ import annotations

import logging
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal
from ..models import MLModel, Well
from ..core.data import load_mw, load_survey, load_time
from ..core.features import CLEANOUT_STATES, FEATURES, PUMPS_ON_STATES, add_features

log = logging.getLogger("ml")
ALGOS = ["mw_only", "rf", "xgb", "lgbm"]
ALGO_LABEL = {"mw_only": "A · Baseline MW-only", "persistence": "A · Persistence", "rf": "B · Random Forest",
              "xgb": "C · XGBoost", "lgbm": "D · LightGBM"}


# ------------------------------------------------------------------ dataset

def well_frame(db: Session, well: Well, bucket_s: int | None = None) -> pd.DataFrame:
    s = get_settings()
    df = load_time(db, well.id, bucket_s=bucket_s or s.resample_s)
    if df.empty:
        return df
    df = add_features(df, load_mw(db, well.id), load_survey(db, well.id), well.sections)
    df["well"] = well.name
    return df


def labeled(df: pd.DataFrame, need_mw: bool = True) -> pd.DataFrame:
    """Baris berlabel: ECD terukur valid, pompa hidup, flow & SPP ada. MW wajib (ECD = MW + APL):
    MW yang diimputasi median akan mengajari model hal yang salah."""
    if df.empty or "ecd" not in df:
        return df.iloc[0:0]
    m = df["ecd"].between(7, 20) & df["state"].isin(PUMPS_ON_STATES) & df["flow_in"].notna() & df["spp"].notna()
    if need_mw:
        m &= df["mw"].between(7, 20)
        # ECD terukur < MW saat pompa hidup = kolom lumpur tidak penuh (loss) atau MW salah titik: bukan ECD sirkulasi
        # normal (ECD = MW + APL, APL ≥ 0). Tidak dijadikan label, supaya model tidak belajar ECD di bawah MW.
        m &= df["ecd"] >= df["mw"] - ECD_BELOW_MW_TOL
    # Catatan: label 'beku' (ecd_stale, ±5–7 mnt setelah pompa hidup lagi) SENGAJA tetap dipakai. Uji LOWO 5 sumur
    # (24 Nov 2026): membuangnya menaikkan MAE rata-rata 0,303 → 0,320 ppg, karena nilai sebelum sambung pipa ≈ ECD
    # sirkulasi sesudahnya. Penanda beku dipakai di alert/margin dan kalibrasi ramalan (core/forecast.py).
    # buang glitch fisik (mis. bit depth 105.888 ft di BDSI 21): bit tidak mungkin jauh di bawah hole depth
    bit, hole = df["bit_depth"], df.get("hole_depth", df["bit_depth"])
    m &= bit.between(0, 40000) & ~(bit > hole + 100)
    return df[m]


MISREAD_PPG = 1.5           # ECD − MW di atas nilai wajar sekitarnya
MISREAD_PSI = 50.0          # setara tekanan minimum yang pasti terlihat di SPP
MISREAD_SPP_FRAC = 0.5      # SPP harus ikut naik ≥ separuh tekanan itu
MISREAD_WINDOW = "12h"      # acuan wajar = median sekitar titik; lebih panjang dari PWD macet 2,5 jam (MUTI 011)


def misread_ecd(d: pd.DataFrame) -> pd.Series:
    """True = ECD terukur salah baca: melonjak jauh di atas sekitarnya tanpa SPP ikut naik. `d` = keluaran labeled() satu sumur.

    Tekanan annulus yang benar-benar naik (pack-off, cutting menumpuk) diteruskan ke SPP. MUTI 011 23 Sep: 19,95 ppg di 650 ft
    = +330 psi, SPP tetap 400 psi → mustahil. Lonjakan yang SPP-nya ikut naik, atau setara tekanan kecil di lubang dangkal
    (BEKA-255 144 ft: 3,5 ppg = 26 psi), tidak bisa dibantah dan TIDAK ditandai. Hanya untuk data training & kesiapan:
    penilaian blind, tampilan, dan kalibrasi tetap memakai semua titik. Jendela memakai titik sesudahnya (non-kausal)."""
    if d.empty or not isinstance(d.index, pd.DatetimeIndex):
        return pd.Series(False, index=d.index)
    roll = dict(window=MISREAD_WINDOW, center=True, min_periods=20)
    x = d["ecd"] - d["mw"]
    up = x - x.rolling(**roll).median()
    q = d["flow_in"].clip(lower=1) ** 1.8                       # SPP ~ flow^1,8: ganti flow bukan kenaikan tekanan annulus
    spp_up = d["spp"] - (d["spp"] / q).rolling(**roll).median() * q
    psi = 0.052 * (d["tvd_bit"].fillna(d["bit_depth"]) if "tvd_bit" in d else d["bit_depth"]) * up
    return (up > MISREAD_PPG) & (psi > MISREAD_PSI) & (spp_up < MISREAD_SPP_FRAC * psi)


def persistence(frame: pd.DataFrame, step_s: int) -> dict:
    """Baseline A persistence: ECD(t) = ECD terukur sebelumnya (hanya bila tepat 1 bucket sebelumnya)."""
    parts = []
    for _, d in frame.groupby("well"):
        prev = d["ecd"].shift(1)
        gap = d.index.to_series().diff().dt.total_seconds()
        ok = prev.notna() & (gap <= step_s * 1.01)
        parts.append(pd.DataFrame({"y": d["ecd"][ok], "p": prev[ok]}))
    if not parts:
        return {"n": 0}
    a = pd.concat(parts)
    return metrics(a["y"].to_numpy(), a["p"].to_numpy())


def _make(algo: str):
    """Hyperparameter sengaja diregularisasi: dengan sedikit sumur, model yang terlalu fleksibel menghafal
    karakter per sumur (uji LOWO 21 Nov 2026: RF default MAE 0,36 vs teregularisasi 0,24 ppg)."""
    if algo == "rf":
        from sklearn.ensemble import RandomForestRegressor
        return RandomForestRegressor(n_estimators=150, min_samples_leaf=50, max_features=0.5, n_jobs=-1, random_state=42)
    if algo == "xgb":
        from xgboost import XGBRegressor
        return XGBRegressor(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.6,
                            min_child_weight=50, reg_lambda=5, n_jobs=-1, random_state=42)
    if algo == "lgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=500, subsample=0.8,
                             subsample_freq=1, colsample_bytree=0.6, reg_lambda=5, random_state=42, verbose=-1)
    raise ValueError(algo)


class MWOnly:
    """Baseline A: ECD = a + b·MW (linear). MW kosong -> prediksi kosong (tidak ditebak)."""

    def fit(self, X, y):
        from sklearn.linear_model import LinearRegression
        self.m = LinearRegression().fit(X[["mw"]].astype(float), y)
        return self

    def predict(self, X):
        mw = X[["mw"]].astype(float)
        out = np.full(len(mw), np.nan)
        ok = mw["mw"].notna().to_numpy()
        if ok.any():
            out[ok] = self.m.predict(mw[ok])
        return out


ECD_BELOW_MW_TOL = 0.05     # ppg; toleransi resolusi MW/ECD


class TreeModel:
    """Model pohon untuk ΔECD = ECD − MW (bagian hidraulik/APL), lalu ECD = MW + Δ.

    MW tetap fitur, tetapi pohon tidak perlu mempelajari ECD absolut (pohon tidak bisa ekstrapolasi ke MW
    sumur lain). Imputasi median dari data training saja (tanpa leakage). MW kosong -> prediksi kosong.
    """
    target = "delta_mw"

    def __init__(self, algo):
        self.algo = algo

    def fit(self, X, y):
        X = X.astype(float)
        self.med = X.median(numeric_only=True)
        self.m = _make(self.algo).fit(X.fillna(self.med), y - X["mw"])
        return self

    def predict(self, X):
        X = X.astype(float)
        # pompa hidup: rugi gesek annulus tidak bisa negatif, jadi ECD ⓥ ≥ MW (keluhan klien 27 Nov: saat loss ECD ⓥ < MW)
        return np.maximum(self.m.predict(X.fillna(self.med)), 0.0) + X["mw"].to_numpy()


def build(algo: str):
    return MWOnly() if algo == "mw_only" else TreeModel(algo)


# ------------------------------------------------------------------ metrik

def metrics(y: np.ndarray, p: np.ndarray, tol: float = 0.1) -> dict:
    e = p - y
    ae = np.abs(e)
    if len(y) == 0:
        return {"n": 0}
    ss = float(((y - y.mean()) ** 2).sum())
    return {"n": int(len(y)), "mae": float(ae.mean()), "rmse": float(np.sqrt((e ** 2).mean())),
            "r2": float(1 - (e ** 2).sum() / ss) if ss > 0 else None,
            "p90": float(np.quantile(ae, 0.9)), "p95": float(np.quantile(ae, 0.95)), "bias": float(e.mean()),
            "within_tol": float((ae <= tol).mean())}


def grouped_bootstrap_ci(frame: pd.DataFrame, n: int = 200, seed: int = 0) -> list[float] | None:
    wells = frame["well"].unique()
    if len(wells) < 2:
        return None
    rng = np.random.default_rng(seed)
    g = {w: frame[frame.well == w] for w in wells}
    vals = []
    for _ in range(n):
        pick = rng.choice(wells, size=len(wells), replace=True)
        d = pd.concat([g[w] for w in pick])
        vals.append(float(np.abs(d["pred"] - d["ecd"]).mean()))
    return [float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))]


def per_state(frame: pd.DataFrame) -> dict:
    out = {}
    for st, d in frame.groupby("state"):
        if len(d) >= 20:
            out[st] = metrics(d["ecd"].to_numpy(), d["pred"].to_numpy())
    cl = frame[frame.state.isin(CLEANOUT_STATES)]
    out["CLEANOUT"] = metrics(cl["ecd"].to_numpy(), cl["pred"].to_numpy()) if len(cl) >= 20 else {"n": int(len(cl))}
    return out


# ------------------------------------------------------------------ training

def train_job(model_id: int, algo: str, blind: list[str], train: list[str], lowo: bool) -> None:
    db = SessionLocal()
    rec = db.get(MLModel, model_id)
    logs: list[str] = []

    def say(m):
        logs.append(f"{datetime.now(timezone.utc):%H:%M:%S} {m}")
        rec.log = "\n".join(logs)
        db.commit()

    try:
        say("memuat data sumur …")
        frames = {}
        for w in db.scalars(select(Well).where(Well.name.in_(train + blind))):
            full = well_frame(db, w)
            d = labeled(full)
            base = labeled(full, need_mw=False)
            no_mw = int((~base["mw"].between(7, 20)).sum()) if len(base) else 0
            below = len(base) - len(d) - no_mw
            why = [f"{no_mw} tanpa MW Rec 04"] if no_mw else []
            why += [f"{below} ECD < MW (loss / MW salah titik)"] if below else []
            if w.name in train and (bad := misread_ecd(d)).any():      # blind tetap dinilai apa adanya
                d = d[~bad]
                why.append(f"{int(bad.sum())} ECD salah baca (melonjak, SPP tetap)")
            say(f"{w.name}: {len(d)} baris berlabel" + (f" (dibuang: {', '.join(why)})" if why else ""))
            if len(d):
                frames[w.name] = d
            del full
        tr_names = [w for w in train if w in frames]
        bl_names = [w for w in blind if w in frames]
        if not tr_names:
            raise RuntimeError("tidak ada sumur training dengan label ECD valid")
        data = pd.concat([frames[w] for w in tr_names])
        res: dict = {"algo": algo, "train_rows": int(len(data)), "experiments": {}}

        algos = [algo] if algo != "all" else ALGOS
        finals: dict = {}
        cv = None
        for a in algos:
            exp: dict = {"label": ALGO_LABEL[a]}
            if lowo and len(tr_names) >= 2:
                say(f"{a}: leave-one-well-out …")
                parts = []
                for w in tr_names:
                    trn = data[data.well != w]
                    tst = frames[w].copy()
                    m = build(a).fit(trn[FEATURES], trn["ecd"])
                    tst["pred"] = m.predict(tst[FEATURES])
                    parts.append(tst)
                cv = pd.concat(parts)
                exp["lowo"] = metrics(cv["ecd"].to_numpy(), cv["pred"].to_numpy())
                exp["lowo_per_well"] = {w: metrics(d["ecd"].to_numpy(), d["pred"].to_numpy()) for w, d in cv.groupby("well")}
                exp["lowo_ci_mae"] = grouped_bootstrap_ci(cv)
            say(f"{a}: fit final + uji blind …")
            final = build(a).fit(data[FEATURES], data["ecd"])
            finals[a] = final
            bref = None
            if bl_names:
                bref = pd.concat([frames[w] for w in bl_names]).copy()
                bref["pred"] = final.predict(bref[FEATURES])
                exp["blind"] = metrics(bref["ecd"].to_numpy(), bref["pred"].to_numpy())
                exp["blind_per_well"] = {w: metrics(d["ecd"].to_numpy(), d["pred"].to_numpy()) for w, d in bref.groupby("well")}
                exp["per_state"] = per_state(bref)
            if cv is not None:
                exp["per_state_lowo"] = per_state(cv)
                if bref is None:
                    exp["per_state"] = exp["per_state_lowo"]
            # interval prediksi: residual LOWO (banyak sumur) lebih representatif daripada 1 sumur blind
            ref = cv if cv is not None else bref
            if ref is not None:
                r = ref["pred"] - ref["ecd"]
                exp["residual_q"] = {st: [float(d.quantile(0.05)), float(d.quantile(0.95))]
                                     for st, d in r.groupby(ref["state"]) if len(d) >= 20}
                exp["residual_q"]["ALL"] = [float(r.quantile(0.05)), float(r.quantile(0.95))]
                exp["interval_source"] = "lowo" if cv is not None else "blind"
            res["experiments"][a] = exp
            cv = None

        # persistence memakai ECD terukur sebelumnya -> pembanding saja, tidak tersedia di run tanpa PWD
        step = get_settings().resample_s
        pers = {"label": ALGO_LABEL["persistence"], "lowo": persistence(data, step)}
        if bl_names:
            pers["blind"] = persistence(pd.concat([frames[w] for w in bl_names]), step)
        res["experiments"]["persistence"] = pers

        def score(k):
            # pilih model dari LOWO (validasi); blind = data uji -> hanya dilaporkan, tidak untuk memilih
            e = res["experiments"][k]
            return (e.get("lowo") or e.get("blind") or {}).get("mae") or 9e9

        if algo == "all" and all(score(k) >= 9e9 for k in algos):
            say("PERINGATAN: tidak ada LOWO (butuh ≥2 sumur train) maupun blind → tidak ada metrik; pilih algoritma manual")
        a = min(algos, key=score) if algo == "all" else algo
        final, exp = finals[a], res["experiments"][a]
        res["chosen"] = a
        res["selection"] = "lowo" if (res["experiments"][a].get("lowo") or {}).get("mae") is not None else "blind"
        q = data[FEATURES].quantile([0.01, 0.99])
        rec.feature_ranges = {f: [None if pd.isna(q.loc[0.01, f]) else float(q.loc[0.01, f]),
                                  None if pd.isna(q.loc[0.99, f]) else float(q.loc[0.99, f])] for f in FEATURES}
        rec.residual_q = exp.get("residual_q", {"ALL": [-0.3, 0.3]})
        imp = getattr(getattr(final, "m", None), "feature_importances_", None)
        if imp is not None:
            tot = float(np.sum(imp)) or 1.0
            rec.importance = dict(sorted({f: float(v) / tot for f, v in zip(FEATURES, imp)}.items(), key=lambda t: -t[1]))
        path = Path(get_settings().model_dir) / f"{rec.name}_v{rec.version}_{a}.joblib"
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": final, "features": FEATURES, "algo": a, "target": getattr(final, "target", "ecd")}, path)
        rec.algo = a
        rec.artifact_path = str(path)
        rec.metrics = res
        rec.features = FEATURES
        rec.train_wells = tr_names
        rec.blind_wells = bl_names
        rec.status = "candidate"
        rec.gates = {**(rec.gates or {}), "qc": False, "blind": bool(bl_names)}
        say(f"selesai: algo terpilih {a}")
    except Exception as e:  # noqa: BLE001
        rec.status = "failed"
        say(f"GAGAL: {e}\n{traceback.format_exc()[-1500:]}")
    finally:
        db.commit()
        db.close()


def start_training(db: Session, algo: str, train: list[str], blind: list[str], lowo: bool, user: str) -> MLModel:
    ver = (db.scalar(select(func.max(MLModel.version)).where(MLModel.name == "ecd")) or 0) + 1
    rec = MLModel(name="ecd", version=ver, algo=algo, status="training", train_wells=train, blind_wells=blind,
                  created_by=user, gates={})
    db.add(rec)
    db.commit()
    threading.Thread(target=train_job, args=(rec.id, algo, blind, train, lowo), daemon=True).start()
    return rec


# ------------------------------------------------------------------ inferensi

_cache: dict[str, dict] = {}


def active_model(db: Session) -> MLModel | None:
    for st in ("production", "shadow"):
        m = db.scalar(select(MLModel).where(MLModel.status == st).order_by(MLModel.promoted_at.desc().nullslast()))
        if m:
            return m
    return db.scalar(select(MLModel).where(MLModel.status == "candidate").order_by(MLModel.id.desc()))


def _load(rec: MLModel) -> dict | None:
    if not rec.artifact_path or not Path(rec.artifact_path).exists():
        return None
    if rec.artifact_path not in _cache:
        _cache[rec.artifact_path] = joblib.load(rec.artifact_path)
    return _cache[rec.artifact_path]


# Kalibrasi ke ECD terukur (PWD) terakhir. Uji blind 28 Nov (v10; BDSI 60, GW339, BLSO-717), MAE bila PWD hilang selama
# 10 mnt / 1 j / 6 j / 24 j: tanpa kalibrasi 0,242 di semua jeda; dengan kalibrasi 0,125 / 0,145 / 0,204 / 0,242.
# Tanpa peluruhan, sesudah 24 j justru 0,376, jadi offset meluruh exp(−umur/CAL_TAU_H) dan reset tiap ganti hole size.
CAL_HALFLIFE = "10min"     # EWMA residual terukur (≈ 20 sampel 30 dtk)
CAL_TAU_H = 6.0
CAL_LOOKBACK_H = 12.0      # riwayat yang perlu dimuat agar offset tersedia di awal jendela tampilan
SMOOTH_WINDOW = "150s"     # median bergulir kausal 2,5 mnt: lompatan antar-sampel 0,007 → 0,001 ppg, MAE tetap


def _smooth_pumps_on(s: pd.Series, pumps: pd.Series) -> pd.Series:
    """Median bergulir kausal per segmen pompa hidup (tidak menyeberang pompa mati)."""
    if not isinstance(s.index, pd.DatetimeIndex) or s.notna().sum() == 0:
        return s
    seg = (pumps != pumps.shift()).cumsum()
    out = s.copy()
    for _, g in s[pumps].groupby(seg[pumps]):
        out.loc[g.index] = g.rolling(SMOOTH_WINDOW, min_periods=1).median()
    return out


def calibration_ewma(df: pd.DataFrame, model_pred: pd.Series) -> pd.Series | None:
    """EWMA kausal (ECD terukur − ECD ⓥ model) pada label valid non-beku; indeks = waktu label. None = tanpa label.
    Dipakai calibration_offset dan simulasi PWD blackout (core/blackout.py)."""
    if not isinstance(df.index, pd.DatetimeIndex) or "ecd" not in df or df["ecd"].notna().sum() == 0:
        return None
    lab = labeled(df.assign(_p=model_pred))
    if "ecd_stale" in lab:
        lab = lab[~lab["ecd_stale"].fillna(False).astype(bool)]
    r = (lab["ecd"] - lab["_p"]).dropna()
    if not len(r):
        return None
    return r.ewm(halflife=pd.Timedelta(CAL_HALFLIFE), times=r.index).mean()


def calibration_offset(df: pd.DataFrame, model_pred: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Offset kausal = EWMA (ECD terukur − ECD ⓥ model) dari label valid terakhir, meluruh dengan umur, nol bila
    hole size berbeda dengan saat label terakhir. Return (offset ppg, umur jam; NaN = belum pernah ada label)."""
    off = pd.Series(0.0, index=df.index)
    age = pd.Series(np.nan, index=df.index)
    ew = calibration_ewma(df, model_pred)
    if ew is None:
        return off, age
    tt = ew.index.asi8
    k = np.searchsorted(tt, df.index.asi8, side="right") - 1
    ok = k >= 0
    a = np.full(len(df), np.nan)
    a[ok] = (df.index.asi8[ok] - tt[k[ok]]) / 3.6e12
    o = np.zeros(len(df))
    o[ok] = ew.to_numpy()[k[ok]]
    if "hole_size" in df:
        hs = df["hole_size"].to_numpy(float)
        pos = df.index.get_indexer(ew.index)         # posisi label di df (label berasal dari df)
        same = np.zeros(len(df), bool)
        hl = hs[pos[k[ok]]]
        same[ok] = (hl == hs[ok]) | np.isnan(hl) | np.isnan(hs[ok])
        o = np.where(same, o, 0.0)
    o = np.where(ok, o * np.exp(-np.nan_to_num(a, nan=np.inf) / CAL_TAU_H), 0.0)
    return pd.Series(o, index=df.index), pd.Series(a, index=df.index)


def predict_frame(rec: MLModel | None, df: pd.DataFrame, calibrate: bool = True, smooth: bool = True) -> pd.DataFrame:
    """Tambahkan ecd_pred, ecd_lo, ecd_hi, ood, confidence. Pompa mati -> ECD ⓥ disuppress (NaN).

    ecd_model = keluaran model mentah (dipakai detektor residual / lonjakan ECD ⓥ dan evaluasi akurasi).
    ecd_pred  = yang ditampilkan & dipakai margin: ecd_model di-smoothing 2,5 mnt + kalibrasi ke PWD terakhir
                (cal_offset, cal_age_h). calibrate/smooth=False untuk evaluasi model murni."""
    out = df.copy()
    for c in ("ecd_pred", "ecd_lo", "ecd_hi", "ecd_model", "cal_offset", "cal_age_h"):
        out[c] = np.nan
    out["ood"] = False
    out["missing_feat"] = 0
    if rec is None or df.empty:
        return out
    art = _load(rec)
    if not art:
        return out
    X = out[art["features"]]
    pumps = out["state"].isin(PUMPS_ON_STATES)
    if pumps.any():
        out.loc[pumps, "ecd_model"] = art["model"].predict(X[pumps])
    pred = _smooth_pumps_on(out["ecd_model"], pumps) if smooth else out["ecd_model"].copy()
    if calibrate:
        off, age = calibration_offset(out, pred)
        out["cal_offset"], out["cal_age_h"] = off.where(pumps), age.where(pumps)
        pred = pred + off
    out["ecd_pred"] = pred
    rq = rec.residual_q or {}
    allq = rq.get("ALL", [-0.3, 0.3])
    lo = out["state"].map(lambda s: rq.get(s, allq)[0]).astype(float)
    hi = out["state"].map(lambda s: rq.get(s, allq)[1]).astype(float)
    # interval prediksi dari residual blind: ECD_true ≈ pred − res
    out["ecd_lo"] = out["ecd_pred"] - hi
    out["ecd_hi"] = out["ecd_pred"] - lo
    rng = rec.feature_ranges or {}
    ood = pd.Series(False, index=out.index)
    for f, (a, b) in rng.items():
        if a is None or b is None or f not in out:
            continue
        span = (b - a) or 1.0
        ood |= (out[f] < a - 0.1 * span) | (out[f] > b + 0.1 * span)
    out["ood"] = ood & pumps
    out["missing_feat"] = X[["flow_in", "spp", "hookload", "rpm", "bit_depth", "mw"]].isna().sum(axis=1)
    return out
