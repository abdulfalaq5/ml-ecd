"""Isi ECD dari ASCII SLB / MWD (klien 28 Des, PUNGUT 073): file time-based tanpa bit depth tetapi membawa ECD PWD
(ECD_VPWD_RT) dan/atau annular pressure (DHAP_UPR). Hanya ECD / ANP yang ditulis ke Rec 02 sumur; kedalaman, flow, dll.
tetap dari Navita. Dulu file ini masuk Rec 01 tanpa kedalaman dan bercampur dengan baris Navita.

ECD turunan dari annular pressure: ECD = ANP / (0,052 × TVD sensor), sensor = bit depth Navita − offset. Offset dikalibrasi
pada titik yang punya ECD PWD dan ANP sekaligus (PUNGUT 073: 227 titik, offset 60 ft, median selisih 0,006 ppg); tanpa
titik kalibrasi → offset PWD section. ECD turunan hanya saat pompa hidup (flow file > flow minimum) dan 7–20 ppg.
Baris yang sudah punya ECD Navita Rec 02 dalam ±60 dtk tidak diisi (Navita diutamakan)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..core.data import load_survey
from ..core.sections import section_at
from ..models import Well
from .parser import ParsedTable

PSI = 0.052
NEAR_S = 60            # ECD Navita sedekat ini → baris file tidak dipakai
PAIR_S = 10            # pasangan ECD PWD ↔ ANP untuk kalibrasi offset
MIN_PAIRS = 20
MAX_CAL_ERR = 0.10     # median |selisih| kalibrasi > ini → ECD turunan tidak dipakai


def is_ecd_fill(pt: ParsedTable) -> bool:
    """Time-based Rec 01 tanpa bit depth, tetapi ada ECD atau annular pressure berisi."""
    df = pt.data
    if pt.basis != "time" or pt.record != 1 or ("bit_depth" in df and df["bit_depth"].notna().any()):
        return False
    return any(c in df and df[c].notna().any() for c in ("ecd", "anp"))


def _asof(left: pd.DataFrame, right: pd.DataFrame, col: str, tol_s: float, direction: str = "nearest") -> pd.Series:
    if right.empty:
        return pd.Series(np.nan, index=left.index)
    m = pd.merge_asof(left[["ts"]].reset_index().sort_values("ts"), right[["ts", col]].dropna().sort_values("ts"),
                      on="ts", direction=direction, tolerance=pd.Timedelta(seconds=tol_s))
    return m.set_index("index")[col].reindex(left.index)


def _tvd_fn(survey: pd.DataFrame | None):
    if survey is None or survey.empty or "tvd" not in survey or survey["tvd"].notna().sum() < 2:
        return lambda md: np.asarray(md, dtype=float)      # tanpa survey: vertikal
    s = survey[["md", "tvd"]].dropna().sort_values("md")
    return lambda md: np.interp(np.asarray(md, dtype=float), s["md"], s["tvd"])


def calibrate_offset(pairs: pd.DataFrame, tvd_at, default: float) -> tuple[float, float | None, int]:
    """Offset sensor (ft di atas bit) yang membuat ANP/(0,052×TVD) paling dekat dengan ECD PWD. → (offset, median |err|, n)."""
    if len(pairs) < MIN_PAIRS:
        return default, None, len(pairs)
    best = (default, np.inf)
    for off in np.arange(0.0, 205.0, 5.0):
        e = pairs["anp"] / (PSI * tvd_at(pairs["bit"] - off)) - pairs["ecd"]
        err = float(np.nanmedian(np.abs(e)))
        if err < best[1]:
            best = (float(off), err)
    return best[0], round(best[1], 3), len(pairs)


def prepare(db: Session, well: Well, pt: ParsedTable) -> ParsedTable:
    """Ubah pt (Rec 01 tanpa bit depth) menjadi isian ECD Rec 02: kolom ts, ecd, anp. Catatan QC ditambahkan ke pt.notes."""
    st = get_settings()
    # catatan kanal rig (RPM / torque mati, dll.) tidak relevan: kanal rig file ini tidak disimpan
    pt.notes = [x for x in pt.notes if "ECD" in x[1] or "Waktu" in x[1]]
    df = pt.data.copy()
    t0, t1 = df["ts"].min(), df["ts"].max()
    nav = pd.read_sql(text("SELECT ts, bit_depth FROM ts_data WHERE well_id=:w AND record=1 AND bit_depth IS NOT NULL "
                           "AND ts BETWEEN :a AND :b ORDER BY ts"), db.connection(),
                      params={"w": well.id, "a": t0 - pd.Timedelta(minutes=5), "b": t1 + pd.Timedelta(minutes=5)})
    if nav.empty:
        raise ValueError("File tanpa bit depth (isi ECD SLB / MWD): belum ada data Rec 01 Navita sumur ini di rentang waktu file "
                         "untuk kedalaman. Upload Rec 01 Navita dulu, lalu upload ulang file ini.")
    nav["ts"] = pd.to_datetime(nav["ts"], utc=True)
    df["bit"] = _asof(df, nav, "bit_depth", 30)
    ecd = df["ecd"].where(df["ecd"].between(7, 20)) if "ecd" in df else pd.Series(np.nan, index=df.index)
    anp = df["anp"].where(df["anp"] > 0) if "anp" in df else pd.Series(np.nan, index=df.index)
    pumps = df["flow_in"] > st.flow_min_gpm if "flow_in" in df and df["flow_in"].notna().any() else pd.Series(True, index=df.index)
    tvd_at = _tvd_fn(load_survey(db, well.id))
    sec = section_at(well.sections, float(np.nanmax(df["bit"])) if df["bit"].notna().any() else None, t1) or {}
    default_off = float(sec.get("pwd_offset_ft") or st.pwd_offset_ft)

    derived = pd.Series(np.nan, index=df.index)
    off, cal_err, npair = default_off, None, 0
    if anp.notna().any():
        # pasangan: ECD PWD dengan ANP terakhir ≤ 10 dtk sebelumnya (SLB menulis keduanya di baris berbeda)
        a = pd.DataFrame({"ts": df["ts"], "anp": anp}).dropna()
        e = pd.DataFrame({"ts": df["ts"], "ecd": ecd, "bit": df["bit"]})[ecd.notna() & df["bit"].notna()]
        e["anp"] = _asof(e, a, "anp", PAIR_S, "backward")
        off, cal_err, npair = calibrate_offset(e.dropna(), tvd_at, default_off)
        if cal_err is not None and cal_err > MAX_CAL_ERR:
            pt.notes.append(("warn", "ECD dari annular pressure tidak dipakai",
                             f"kalibrasi terhadap ECD PWD meleset {cal_err:.2f} ppg (median, {npair} titik) > {MAX_CAL_ERR} ppg"))
        else:
            sensor_tvd = tvd_at(df["bit"] - off)
            with np.errstate(divide="ignore", invalid="ignore"):
                d = anp / (PSI * sensor_tvd)
            derived = d.where(pumps & d.between(7, 20) & df["bit"].notna())
            how = (f"offset sensor {off:g} ft di atas bit, dikalibrasi pada {npair} titik ECD PWD (median selisih {cal_err:.3f} ppg)"
                   if cal_err is not None else f"offset sensor {off:g} ft dari section (tanpa titik kalibrasi: < {MIN_PAIRS} pasangan ECD PWD)")
            pt.notes.append(("info" if cal_err is not None else "warn", "ECD dari annular pressure",
                             f"ECD = ANP / (0,052 × TVD sensor), {how}; hanya saat pompa hidup"))
    out = pd.DataFrame({"ts": df["ts"], "ecd": ecd.fillna(derived), "anp": anp})
    out["_src"] = np.where(ecd.notna(), "pwd", np.where(derived.notna(), "anp", ""))
    out = out[out["ecd"].notna()]

    # Navita diutamakan: lewati baris yang sudah punya ECD Rec 02 dalam ±60 dtk
    have = pd.read_sql(text("SELECT ts, ecd FROM ts_data WHERE well_id=:w AND record=2 AND ecd IS NOT NULL AND ts BETWEEN :a AND :b"),
                       db.connection(), params={"w": well.id, "a": t0 - pd.Timedelta(minutes=2), "b": t1 + pd.Timedelta(minutes=2)})
    skipped = 0
    if not have.empty and not out.empty:
        have["ts"] = pd.to_datetime(have["ts"], utc=True)
        near = _asof(out, have, "ecd", NEAR_S).notna()
        skipped = int(near.sum())
        out = out[~near]
    if out.empty:
        raise ValueError("File tanpa bit depth (isi ECD SLB / MWD): tidak ada ECD baru untuk diisi"
                         + (f" ({skipped} titik sudah ada ECD Navita Rec 02)" if skipped else
                            " (ECD / annular pressure kosong saat pompa hidup)"))
    tz = get_settings().display_tz
    n_pwd, n_anp = int((out["_src"] == "pwd").sum()), int((out["_src"] == "anp").sum())
    pt.notes.insert(0, ("ok", "Isi ECD (file tanpa bit depth)",
                        f"{len(out)} titik ECD ke Rec 02, {out['ts'].min().tz_convert(tz):%d %b %H:%M}–{out['ts'].max().tz_convert(tz):%H:%M} WIB "
                        f"({n_pwd} ECD PWD, {n_anp} dari annular pressure); kedalaman & kanal rig tetap dari Navita, "
                        "kanal rig file ini tidak disimpan" + (f"; {skipped} titik dilewati karena sudah ada ECD Navita" if skipped else "")))
    pt.record = 2
    pt.fill_ecd = True
    pt.data = out.drop(columns="_src").reset_index(drop=True)
    pt.mapped = {k: v for k, v in pt.mapped.items() if k in ("ecd", "anp", "hole_depth")}
    return pt
