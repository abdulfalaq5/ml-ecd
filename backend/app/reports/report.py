"""Laporan: ringkasan otomatis + narasi AI opsional (hanya RINGKASAN hasil yang dikirim, bukan data mentah)."""
from __future__ import annotations

import io
import json
import logging
from datetime import datetime

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..anomaly import detectors as dt
from ..core.analysis import compute, detector_params, f
from ..models import Event, IngestFile, MLModel, Well

log = logging.getLogger("report")
APP_NAME = "Paningal Sense"
KINDS = {"daily": "Laporan Harian ECD", "event": "Laporan Event / Studi Kasus",
         "model": "Laporan Evaluasi Model", "qc": "Laporan QC Data",
         "rathole": "Studi Kasus Rathole (H1–H3)", "blackout": "Uji Metrik ECD ⓥ — Simulasi PWD Blackout",
         "ecd_test": "Uji ECD Prediksi vs Terukur (R²)", "forecast": "Laporan ECD Forecast (Rencana & Margin)"}


# Aturan state (app/core/features.derive_state), ditulis untuk pembaca laporan. Ambang dari konfigurasi sistem.
STATE_RULES = {
    "DRILL_ROT": "pompa hidup, bit di dasar, putar, ROP > 0",
    "SLIDE": "pompa hidup, bit di dasar, tanpa putar, ROP > 0",
    "REAM": "pompa hidup, bit di atas dasar, pipa bergerak, putar",
    "WASH": "pompa hidup, bit di atas dasar, pipa bergerak, tanpa putar",
    "CIRC": "pompa hidup, pipa diam (atau di dasar tanpa ROP)",
    "TRIP": "pompa mati, pipa bergerak",
    "STATIC": "pompa mati, pipa diam (stand down, sambung pipa, flow check)",
    "UNKNOWN": "kanal bit depth & flow kosong",
}


STATE_MAX_GAP_S = 300      # sampel berlaku sampai sampel berikutnya, maks 5 menit; jeda lebih lama = tanpa data


def state_table(db: Session, well: Well, t0, t1) -> list[dict]:
    """Jam per state operasi (berbobot durasi). Data surface di-bucket 30 detik (resolusi training), tiap baris diberi
    satu state (app/core/features.derive_state) dan berlaku sampai baris berikutnya, maks STATE_MAX_GAP_S. Jadi rekaman
    jarang (rig LAS PDSI ±1 sampel/menit) tidak terhitung sebagai 'tanpa data'. Sisa periode = tanpa data."""
    from ..config import get_settings
    from ..core.data import load_time, time_range
    from ..core.features import PUMPS_ON_STATES, STATES, derive_state
    cfg = get_settings()
    lo, hi = time_range(db, well.id)
    if lo is None:
        return []
    a = pd.Timestamp(t0 or lo)
    b = pd.Timestamp(t1 or hi)
    df = load_time(db, well.id, a, b, bucket_s=30)
    if df.empty:
        return []
    st = derive_state(df)
    nxt = df.index.to_series().shift(-1).fillna(min(b, df.index[-1] + pd.Timedelta(seconds=30)))
    dur = (nxt - df.index.to_series()).dt.total_seconds().clip(lower=0, upper=STATE_MAX_GAP_S)
    ecd_ok = df["ecd"].between(7, 20) if "ecd" in df else pd.Series(False, index=df.index)
    span_h = max((b - a).total_seconds() / 3600, 0)
    order = ["DRILL_ROT", "SLIDE", "REAM", "WASH", "CIRC", "TRIP", "STATIC", "UNKNOWN"]
    hours = (dur.groupby(st).sum() / 3600)
    rows, used = [], 0.0
    for k in sorted(hours.index, key=lambda x: order.index(x) if x in order else 99):
        h = float(hours[k])
        used += h
        rows.append({"state": k, "operasi": STATES.get(k, k), "pompa": "hidup" if k in PUMPS_ON_STATES else "mati",
                     "aturan": STATE_RULES.get(k, ""), "jam": round(h, 1),
                     "persen": round(100 * h / span_h, 1) if span_h else None,
                     "jam_ecd_terukur": round(float(dur[(st == k) & ecd_ok].sum()) / 3600, 1)})
    gap = span_h - used
    if gap >= 0.1:
        rows.append({"state": "—", "operasi": "Tanpa data (jeda rekaman / di luar rentang data)", "pompa": "", "aturan": "",
                     "jam": round(gap, 1), "persen": round(100 * gap / span_h, 1) if span_h else None, "jam_ecd_terukur": 0.0})
    rows.append({"state": "", "operasi": f"Cara hitung: data surface per 30 detik diberi satu state; tiap baris berlaku sampai "
                 f"baris berikutnya (maks {STATE_MAX_GAP_S // 60} menit). Ambang: flow > {cfg.flow_min_gpm:g} gpm, di dasar ≤ "
                 f"{cfg.on_bottom_ft:g} ft dari hole depth, bergerak > {cfg.block_move_ft_s:g} ft/s, putar > {cfg.rpm_min:g} RPM.",
                 "pompa": "", "aturan": "", "jam": None, "persen": None, "jam_ecd_terukur": None})
    return rows


def blackout_summary(db: Session, well: Well, t0: datetime | None, t1: datetime | None, params: dict) -> tuple[dict, pd.DataFrame | None]:
    """Laporan uji metrik ECD ⓥ: mode 'window' (satu jendela blackout) atau 'sweep' (uji massal)."""
    from ..core import blackout as bk
    p = params or {}
    tol = float(p.get("tol") or 0.2)
    if p.get("mode") == "sweep":
        r = bk.sweep(db, well, t0, t1, float(p.get("length_h") or 6), float(p.get("step_h") or 2), tol)
        frame = None
    else:
        if not t0 or not t1:
            raise ValueError("Isi awal & akhir blackout")
        r = bk.simulate(db, well, t0, t1, int(p.get("pre_min") or 60), int(p.get("post_min") or 60), tol)
        frame = r.pop("frame", None)
        r.pop("series", None)
    out = {**r, "mode": p.get("mode") or "window", "params": p,
           "metrics_table": [{"metode": bk.METHODS[k], **v} for k, v in (r.get("metrics") or r.get("overall") or {}).items()]}
    if p.get("event"):
        out["event"] = p["event"]
    return out, frame


FC_CHART_POINTS = 1200
OP_LABEL = {"drill": "Bor", "circ": "Sirkulasi", "static": "Pompa mati / diam"}


def _thin(sr: dict | None, n: int = FC_CHART_POINTS) -> dict | None:
    """Kurangi titik deret waktu untuk disimpan di laporan (ringkasan & tabel per jam dihitung dari data penuh)."""
    if not sr or len(sr.get("t") or []) <= n:
        return sr
    k = -(-len(sr["t"]) // n)
    return {c: v[::k] for c, v in sr.items()}


WINDOW_ROWS = [("md", "Kedalaman bit (MD)", "ft"), ("tvd", "TVD", "ft"), ("mw", "Mud weight", "ppg"), ("ecd", "ECD sirkulasi", "ppg"), ("ecd_p10", "ECD P10", "ppg"),
               ("ecd_p90", "ECD P90", "ppg"), ("apl", "ECD − MW", "ppg"), ("hydrostatic_psi", "Tekanan hidrostatik", "psi"), ("apl_psi", "Annular pressure loss", "psi"),
               ("bhcp_psi", "BHCP", "psi"), ("gradient_psi_ft", "Gradien ECD", "psi/ft"), ("pp", "PP di bit", "ppg"), ("sfg", "SFG di bit", "ppg"),
               ("fg", "FG (terkecil bit / open hole)", "ppg"), ("lower_oh", "Batas bawah tertinggi open hole", "ppg"), ("m_pp", "Margin ECD − PP", "ppg"), ("m_sfg", "Margin ECD − SFG", "ppg"),
               ("m_fg", "Margin FG − ECD", "ppg"), ("m_fg_p90", "Margin FG − ECD P90", "ppg"), ("m_static", "Margin statis MW − batas bawah", "ppg")]


def forecast_summary(db: Session, well: Well, params: dict) -> dict:
    """Laporan ECD Forecast: rencana, ramalan, margin, dan (bila data asli sudah dibuka) regresi ramalan vs terukur.
    Dihitung ulang dari rencana yang dikirim halaman ECD Forecast."""
    from pydantic import ValidationError
    from ..routers.forecast import ForecastIn, run_forecast
    try:
        body = ForecastIn(**params)
    except ValidationError:
        raise ValueError("Laporan ECD Forecast dibuat dari halaman ECD Forecast (butuh rencana operasi)") from None
    r = run_forecast(db, well, body)
    m = r.get("model") or {}
    return {"t_cut": r["t_cut"], "reference": r["reference"], "warnings": r["warnings"], "forecast": r["summary"],
            "model": f"{m['name']} ({m['status']})" if m.get("name") else None, "ppfg": r["ppfg"], "hydraulics": r["hydraulics"],
            "section": r["section"], "cfg": r["cfg"], "has_actual": r["has_actual"], "metrics": r["metrics"], "regression": r["regression"],
            "plan_table": [{"no": i + 1, "operasi": OP_LABEL.get(s.op, s.op), "jam": s.hours, "target_md_ft": s.to_md, "flow_gpm": s.flow,
                            "rpm": s.rpm, "wob_klb": s.wob if s.op == "drill" else None, "rop_ft_jam": s.rop if s.op == "drill" else None, "mw_ppg": s.mw} for i, s in enumerate(body.plan)],
            "connections": body.connections, "hourly": r["hourly"], "params": params, "window": r["window"], "spp_last": r["spp_last"], "ecd_last": r["ecd_last"],
            "chart": {"t_cut": r["t_cut"], "summary": r["summary"], "timeline": _thin(r["timeline"]), "history": _thin(r["history"]),
                      "continuous": _thin(r["continuous"]), "actual": _thin(r["actual"]), "profile": r["profile"]}}


def forecast_frame(s: dict) -> pd.DataFrame | None:
    """Sheet 'Data' laporan forecast dari grafik yang tersimpan (angka tetap sama walau data sumur bertambah)."""
    tl = (s.get("chart") or {}).get("timeline")
    if not tl:
        return None
    df = pd.DataFrame(tl)
    df.index = pd.to_datetime(df.pop("t"), utc=True)
    return df


DET_FIELDS = ("start", "end", "level", "detector", "label", "md", "state", "summary", "rec")
MAX_DETAIL = 2000          # batas aman baris detail di JSON laporan (dinyatakan di laporan bila terpotong)


def alert_section(dets: list[dict], flt: dict | None, det_params: dict) -> dict:
    """Saring alert sesuai kriteria pembuat laporan, ringkas per jenis, dan sertakan kriteria tiap jenis.
    flt: {"min_level": ADVISORY|WARNING|CRITICAL, "exclude": [kunci detektor]}. Semua alert yang disembunyikan
    tetap dihitung (jumlah per jenis), supaya laporan jujur tentang apa yang tidak ditampilkan."""
    flt = flt or {}
    order = dt.LEVEL_ORDER
    min_level = flt.get("min_level") if flt.get("min_level") in order else "ADVISORY"
    excl = set(flt.get("exclude") or [])
    rank = {lv: i for i, lv in enumerate(order)}
    keep = [d for d in dets if rank.get(d.get("level"), 0) >= rank[min_level] and d.get("detector") not in excl]
    by: dict[str, dict] = {}
    for d in dets:
        k = d.get("detector") or d.get("label")
        g = by.setdefault(k, {"detector": k, "label": d.get("label"), "total": 0, "shown": 0,
                              "levels": {lv: 0 for lv in order}, "first": None, "last": None, "md_min": None, "md_max": None})
        g["total"] += 1
        g["levels"][d.get("level")] = g["levels"].get(d.get("level"), 0) + 1
    for d in keep:
        g = by[d.get("detector") or d.get("label")]
        g["shown"] += 1
        g["first"] = min(filter(None, [g["first"], d.get("start")]))
        g["last"] = max(filter(None, [g["last"], d.get("end") or d.get("start")]))
        if d.get("md") is not None:
            g["md_min"] = d["md"] if g["md_min"] is None else min(g["md_min"], d["md"])
            g["md_max"] = d["md"] if g["md_max"] is None else max(g["md_max"], d["md"])
    for g in by.values():
        g["level_max"] = next((lv for lv in reversed(order) if g["levels"].get(lv)), None)
        g["excluded"] = g["detector"] in excl
    types = sorted(by.values(), key=lambda g: (-rank.get(g["level_max"] or "ADVISORY", 0), -g["total"]))
    crit = {c["detector"]: c for c in dt.criteria(det_params)}
    return {
        "alert_filter": {"min_level": min_level, "exclude": sorted(excl),
                         "exclude_labels": [dt.LABELS.get(k, k) for k in sorted(excl)]},
        "detections_total": len(dets), "detections_shown": len(keep), "detections_hidden": len(dets) - len(keep),
        "alert_types": types,
        "alert_criteria": [crit[g["detector"]] for g in types if g["detector"] in crit],
        "detections": [{k: d.get(k) for k in DET_FIELDS} for d in keep][:MAX_DETAIL],
        "detections_truncated": len(keep) > MAX_DETAIL,
    }


def build_summary(db: Session, kind: str, well: Well | None, t0: datetime | None, t1: datetime | None,
                  params: dict | None = None) -> tuple[dict, pd.DataFrame | None]:
    s: dict = {"kind": kind, "title": KINDS.get(kind, kind), "well": well.name if well else None,
               "period": [t0.isoformat() if t0 else None, t1.isoformat() if t1 else None]}
    frame = None
    if kind == "blackout" and well:
        b, frame = blackout_summary(db, well, t0, t1, params or {})
        s.update({k: v for k, v in b.items() if k not in ("well", "t0", "t1")})
        s["period"] = [b.get("t0"), b.get("t1")]
    elif kind in ("daily", "event") and well:
        r = compute(db, well, t0, t1, points=3000)
        # periode kosong = 1 jam terakhir data (compute); tabel state & event memakai periode yang sama (klien 19 Des:
        # laporan "60 mnt" tetapi tabel state 64 jam = seluruh data sumur)
        t0, t1 = r.get("t0") or t0, r.get("t1") or t1
        s["period"] = [pd.Timestamp(t0).isoformat() if t0 is not None else None, pd.Timestamp(t1).isoformat() if t1 is not None else None]
        if not r.get("empty"):
            df = r["df_full"]  # resolusi hitung penuh: menit per level/state dihitung akurat
            frame = df
            ref = df["ecd_ref"].dropna()
            mu = pd.concat([df.get("margin_up_bit"), df.get("margin_up_oh")], axis=1).min(axis=1).dropna() if "margin_up_bit" in df else pd.Series(dtype=float)
            step = r["calc_bucket_s"]
            s.update({
                "ecd_mean": f(ref.mean()), "ecd_max": f(ref.max()),
                "ecd_source": "terukur" if df["ecd"].notna().any() else "prediksi ⓥ",
                "margin_up_min": f(mu.min()) if len(mu) else None,
                "margin_low_min": f(df["margin_low"].min()) if "margin_low" in df else None,
                "level_minutes": {k: round(int(v) * step / 60) for k, v in df["level"].value_counts().items()},
                "state_minutes": {k: round(int(v) * step / 60) for k, v in df["state"].value_counts().items()},
                "state_table": state_table(db, well, t0, t1),
                **alert_section(r["detections"], (params or {}).get("alerts"), detector_params(db)),
                "model": f"ecd-{r['model'].algo} v{r['model'].version} ({r['model'].status})" if r["model"] else None,
                "ppfg": f"Rec 03 v{r['ppfg'].version} ({r['ppfg'].status})" if r["ppfg"] else "belum ada PPFG approved",
                "data_minutes": round(len(df) * step / 60),
            })
        evq = select(Event).where(Event.well_id == well.id)
        if t0:
            evq = evq.where(Event.onset >= t0)
        if t1:
            evq = evq.where(Event.onset <= t1)
        s["events"] = [{"onset": e.onset.isoformat(), "level": e.level, "category": e.category,
                        "review": e.review_status, "md": e.md} for e in db.scalars(evq.order_by(Event.onset))]
    elif kind == "rathole" and well:
        from ..core.rathole import analyze
        a = analyze(db, well)
        p1, p2 = a.get("phase1") or {}, a.get("phase2") or {}
        s.update({
            "well_section": a.get("section"), "shoe_md": a.get("shoe_md"), "rathole": a.get("rathole"),
            "model": a.get("model"), "message": a.get("message"),
            "phase1": {k: v for k, v in p1.items() if k not in ("series", "daily")} or None,
            "phase2": {k: v for k, v in p2.items() if k not in ("series", "daily", "detections")} or None,
            "phase1_daily": p1.get("daily"), "phase2_daily": p2.get("daily"),
            "zone_table": a.get("zone_table"), "events": a.get("events"), "caveats": a.get("caveats"),
        })
    elif kind == "forecast" and well:
        s.update(forecast_summary(db, well, params or {}))
        s["period"] = [s["forecast"]["start"], s["forecast"]["end"]]
    elif kind == "ecd_test" and well:
        from ..core import ecd_test
        r = ecd_test.run(db, well, t0, t1, float((params or {}).get("tol") or 0.2))
        frame = r.pop("_frame", None)
        s.update({k: v for k, v in r.items() if k not in ("t0", "t1")})
        s["period"] = [r["t0"], r["t1"]]
    elif kind == "model":
        m = db.scalar(select(MLModel).where(MLModel.status.in_(["production", "shadow", "candidate"])).order_by(MLModel.id.desc()))
        if m:
            s["model"] = {"name": f"ecd-{m.algo} v{m.version}", "status": m.status, "train_wells": m.train_wells,
                          "blind_wells": m.blind_wells, "metrics": m.metrics, "importance": m.importance, "gates": m.gates}
    elif kind == "qc":
        q = select(IngestFile)
        if well:
            q = q.where(IngestFile.well_id == well.id)
        s["files"] = [{"file": r.filename, "record": r.record, "basis": r.basis, "rows": r.rows, "qc": r.qc}
                      for r in db.scalars(q.order_by(IngestFile.id.desc()).limit(200))]
    return s, frame


SYSTEM = (
    "Anda menulis paragraf ringkasan untuk laporan monitoring ECD pengeboran (PHR). "
    "Tulis dalam Bahasa Indonesia, 1–2 paragraf pendek, gaya teknis netral. "
    "Gunakan hanya angka yang ada di data ringkasan; jangan menebak penyebab atau memberi perintah operasi. "
    "Sebut ECD prediksi sebagai 'estimasi' bila sumbernya prediksi. Akhiri dengan hal yang perlu diverifikasi engineer."
)


def ai_enabled() -> bool:
    """AI dipakai hanya bila ANTHROPIC_API_KEY diisi di .env."""
    return bool(get_settings().anthropic_api_key.strip())


def ai_narrative(summary: dict) -> tuple[str | None, str | None]:
    """(teks, None) bila sukses; (None, alasan) bila AI tidak tersedia / gagal."""
    s = get_settings()
    if not ai_enabled():
        return None, "API key AI belum diisi"
    try:
        import anthropic
    except ImportError:
        return None, "library anthropic tidak terpasang"

    slim = {k: v for k, v in summary.items() if k not in ("files", "windows", "chart", "params", "narrative_source", "narrative_note", "alert_criteria")}
    if isinstance(slim.get("detections"), list):
        slim["detections"] = slim["detections"][:60]   # AI cukup contoh; jumlah per jenis ada di alert_types
    if isinstance(slim.get("regression"), dict):
        slim["regression"] = {k: v for k, v in slim["regression"].items() if k != "scatter"}
    client = anthropic.Anthropic(api_key=s.anthropic_api_key.strip())
    try:
        resp = client.messages.create(
            model=s.ai_model,
            max_tokens=4000,
            system=SYSTEM,
            messages=[{"role": "user", "content": "Data ringkasan (JSON):\n" + json.dumps(slim, ensure_ascii=False, default=str)}],
        )
    except anthropic.AuthenticationError:
        return None, "API key AI ditolak (cek ANTHROPIC_API_KEY)"
    except anthropic.APIConnectionError:
        log.exception("AI: koneksi gagal")
        return None, "koneksi ke layanan AI gagal"
    except anthropic.RateLimitError:
        return None, "batas pemakaian AI tercapai, coba lagi nanti"
    except anthropic.APIStatusError as e:
        log.exception("AI: error API")
        return None, f"layanan AI error {e.status_code}"
    if resp.stop_reason == "refusal":
        return None, "AI menolak membuat narasi"
    text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
    return (text, None) if text else (None, "AI tidak mengembalikan teks")


# ---------------- narasi otomatis tanpa AI (templat dari angka ringkasan) ----------------

def _wib(iso) -> str:
    if not iso:
        return "—"
    return pd.Timestamp(iso).tz_convert(get_settings().display_tz).strftime("%d %b %Y %H:%M")


def _n(v, d=2) -> str:
    return "—" if v is None else f"{float(v):.{d}f}"


def _top(items: list, key: str, k: int = 3) -> str:
    cnt: dict = {}
    for x in items or []:
        cnt[x.get(key)] = cnt.get(x.get(key), 0) + 1
    return ", ".join(f"{a} ({b})" for a, b in sorted(cnt.items(), key=lambda t: -t[1])[:k])


def template_narrative(s: dict) -> str:
    kind, well = s.get("kind"), s.get("well") or "—"
    per = s.get("period") or [None, None]
    lines: list[str] = []
    if kind in ("daily", "event"):
        if s.get("ecd_mean") is None and not s.get("detections"):
            return f"Tidak ada data untuk sumur {well} pada periode yang dipilih."
        lines.append(f"Sumur {well}, periode " + (f"{_wib(per[0])} – {_wib(per[1])} WIB " if per[0] and per[1] else "default (data terakhir) ") +
                     f"({s.get('data_minutes', 0)} menit data). ECD {s.get('ecd_source', '—')} rata-rata {_n(s.get('ecd_mean'))} ppg, "
                     f"maksimum {_n(s.get('ecd_max'))} ppg.")
        if s.get("margin_up_min") is not None or s.get("margin_low_min") is not None:
            lines.append(f"Margin ke FG minimum {_n(s.get('margin_up_min'))} ppg dan margin ke PP minimum {_n(s.get('margin_low_min'))} ppg ({s.get('ppfg')}).")
        else:
            lines.append(f"Margin terhadap FG/batas bawah belum dihitung ({s.get('ppfg') or 'PPFG belum approved'}).")
        lv = {k: v for k, v in (s.get("level_minutes") or {}).items() if k != "NORMAL" and v}
        if lv:
            lines.append("Waktu pada level di atas NORMAL: " + ", ".join(f"{k} {v} mnt" for k, v in lv.items()) + ".")
        det = s.get("detections") or []
        af = s.get("alert_filter") or {}
        crit = []
        if af.get("min_level", "ADVISORY") != "ADVISORY":
            crit.append(f"level {af['min_level']} ke atas")
        if af.get("exclude_labels"):
            crit.append("tanpa " + ", ".join(af["exclude_labels"]))
        hid = s.get("detections_hidden") or 0
        tail = (f" (kriteria laporan: {'; '.join(crit)}; {hid} indikasi lain tidak ditampilkan)" if crit and hid
                else f" (kriteria laporan: {'; '.join(crit)})" if crit else "")
        if det:
            lines.append(f"Terdeteksi {len(det)} indikasi{tail}; terbanyak: {_top(det, 'label')}.")
        elif hid:
            lines.append(f"Tidak ada indikasi yang memenuhi kriteria laporan{tail}.")
        else:
            lines.append("Tidak ada indikasi anomali terdeteksi pada data yang tersedia.")
        ev = s.get("events") or []
        if ev:
            lines.append(f"Event tercatat pada periode ini: {len(ev)} ({_top(ev, 'category')}).")
        lines.append(f"Model: {s.get('model') or 'belum ada model aktif'}.")
        lines.append("Perlu diverifikasi engineer: setiap indikasi di atas terhadap kondisi rig (returns, cuttings, pit, laporan lumpur) sebelum disimpulkan.")
    elif kind == "model":
        m = s.get("model")
        if not m:
            return "Belum ada model untuk dievaluasi."
        met = m.get("metrics") or {}
        ex = met.get("experiments") or {}
        ch = met.get("chosen")
        lines.append(f"Model {m.get('name')} (status {m.get('status')}), dilatih pada {', '.join(m.get('train_wells') or []) or '—'}; "
                     f"sumur blind: {', '.join(m.get('blind_wells') or []) or '—'}. Algoritma terpilih: {ch or '—'} (dipilih dari {met.get('selection', 'LOWO')}).")
        base, best = ex.get("mw_only") or {}, ex.get(ch) or {}
        if best:
            lines.append(f"MAE LOWO {_n((best.get('lowo') or {}).get('mae'), 3)} ppg vs baseline MW-only {_n((base.get('lowo') or {}).get('mae'), 3)} ppg; "
                         f"MAE blind {_n((best.get('blind') or {}).get('mae'), 3)} ppg vs MW-only {_n((base.get('blind') or {}).get('mae'), 3)} ppg.")
            bw = best.get("blind_per_well") or {}
            if bw:
                lines.append("Per sumur blind: " + "; ".join(f"{w} MAE {_n(v.get('mae'), 3)} (bias {_n(v.get('bias'), 3)})" for w, v in bw.items()) + ".")
        g = m.get("gates") or {}
        lines.append(f"Promotion gate terpenuhi {sum(bool(v) for v in g.values())}/6.")
        lines.append("Perlu diverifikasi engineer: akurasi per operating state (terutama clean-out) dan sumur blind sebelum promosi.")
    elif kind == "qc":
        f = s.get("files") or []
        bad = [x for x in f if any((q or {}).get("level") in ("warn", "error", "critical") for q in (x.get("qc") or []))]
        lines.append(f"{len(f)} file ter-ingest{' untuk sumur ' + well if s.get('well') else ''}, {len(bad)} file dengan peringatan QC (level warn/error).")
        if bad:
            lines.append("Contoh file dengan temuan: " + "; ".join(x.get("file", "") for x in bad[:5]) + ".")
        lines.append("Perlu diverifikasi: temuan QC sebelum QC sign-off.")
    elif kind == "rathole":
        if s.get("message"):
            return s["message"]
        rh, p1, p2 = s.get("rathole") or {}, s.get("phase1") or {}, s.get("phase2") or {}
        lines.append(f"Sumur {well} (section {s.get('well_section') or '—'}): zona rathole {_n(rh.get('top_md'), 0)}–{_n(rh.get('base_md'), 0)} ftMD "
                     f"({_n(rh.get('length_ft'), 0)} ft open hole) berlaku sejak {_wib(rh.get('since'))} WIB.")
        if p1:
            ir = p1.get("in_rathole_depth") or {}
            lines.append(f"Fase 1 ({_wib(p1.get('t0'))} – {_wib(p1.get('t1'))}, ECD terukur tersedia): ECD ⓥ vs terukur MAE {_n(p1.get('mae'), 3)} ppg, "
                         f"bias {_n(p1.get('bias'), 3)} ppg, {_n(p1.get('coverage_pct'), 0)}% titik di dalam interval (n={p1.get('n')}). "
                         + (f"Saat bit di kedalaman rathole: MAE {_n(ir.get('mae'), 3)}, bias {_n(ir.get('bias'), 3)}, ECD−MW {_n(ir.get('ecd_minus_mw_med'))} ppg." if ir else ""))
        if p2:
            d = [x for x in (s.get("phase2_daily") or []) if x.get("spp_per_100gpm") and (x.get("pump_minutes") or 0) >= 240]  # hari dengan pompa ≥ 4 jam saja
            lines.append(f"Fase 2 (sejak {_wib(p2.get('t0'))}): pompa hidup {_n((p2.get('pump_minutes') or 0) / 60, 1)} jam, "
                         f"{_n((p2.get('rathole_pump_minutes') or 0) / 60, 1)} jam di zona rathole; ECD ⓥ median {_n(p2.get('ecd_pred_med'))} ppg (maks {_n(p2.get('ecd_pred_max'))}).")
            if len(d) >= 2:
                lines.append(f"SPP per 100 gpm berubah dari {_n(d[0]['spp_per_100gpm'], 0)} ({d[0]['date']}) ke {_n(d[-1]['spp_per_100gpm'], 0)} psi ({d[-1]['date']}).")
        zt = s.get("zone_table") or []
        if zt:
            tot_r, tot_a = sum(z.get("rathole", 0) for z in zt), sum(z.get("atas_shoe", 0) for z in zt)
            top = sorted(zt, key=lambda z: -z.get("rathole", 0))[:3]
            lines.append(f"Indikasi fase 2: {tot_r} di zona rathole vs {tot_a} di atas shoe; terbanyak di rathole: "
                         + ", ".join(f"{z['label']} ({z['rathole']})" for z in top) + ".")
        for c in (s.get("caveats") or [])[:3]:
            lines.append("Catatan: " + c)
        lines.append("Perlu diverifikasi engineer: kecocokan indikasi dengan laporan harian (DDR) dan kondisi lubang aktual.")
    elif kind == "blackout":
        lines += blackout_narrative(s)
    elif kind == "ecd_test":
        lines += ecd_test_narrative(s)
    elif kind == "forecast":
        lines += forecast_narrative(s)
    else:
        return ""
    return "\n".join(lines)


def forecast_narrative(s: dict) -> list[str]:
    fc, ref = s.get("forecast") or {}, s.get("reference") or {}
    out = [f"ECD Forecast sumur {s.get('well') or '—'} mulai {_wib(fc.get('start'))} sampai {_wib(fc.get('end'))} WIB ({_n(fc.get('hours'), 1)} jam), "
           f"{_n(fc.get('md_start'), 0)} → {_n(fc.get('md_end'), 0)} ft MD, {fc.get('connections', 0)} sambung pipa. "
           f"Acuan 1 jam terakhir: MW {_n(ref.get('mw'))} ppg, flow {_n(ref.get('flow'), 0)} gpm, ECD − MW {_n(ref.get('apl'))} ppg."]
    mx, mg = fc.get("ecd_circ_max"), fc.get("margin_min")
    if mx:
        out.append(f"Estimasi ECD sirkulasi tertinggi {_n(mx['ecd'])} ppg pada {_wib(mx['time'])} WIB di {_n(mx['md'], 0)} ft.")
    if mg:
        v = s.get("ppfg") or {}
        out.append(f"Margin terkecil {_n(mg['margin'])} ppg ke {mg['kind']} pada {_wib(mg['time'])} WIB di {_n(mg['md'], 0)} ft (PPFG v{v.get('version')}, {v.get('status')})"
                   + (": PPFG belum approved, hanya untuk uji coba." if v.get("status") != "approved" else "."))
        first = next(((lv, fc["first"][lv]) for lv in ("CRITICAL", "WARNING", "ADVISORY") if (fc.get("first") or {}).get(lv)), None)
        out.append(f"Level tertinggi {first[0]}, pertama kali {_wib(first[1]['time'])} WIB di {_n(first[1]['md'], 0)} ft." if first
                   else "Tidak ada alert margin sepanjang rencana.")
    else:
        out.append("Margin tidak dihitung: PPFG tidak dipilih atau belum ada.")
    w = s.get("window")
    if w:
        a, b = w["start"], w["end"]
        out.append(f"Awal → akhir rencana: ECD {_n(a['ecd'])} → {_n(b['ecd'])} ppg (P10–P90 di akhir {_n(b['ecd_p10'])}–{_n(b['ecd_p90'])}), ECD − MW {_n(a['apl'])} → {_n(b['apl'])} ppg, "
                   f"hidrostatik {_n(a['hydrostatic_psi'], 0)} → {_n(b['hydrostatic_psi'], 0)} psi, BHCP {_n(a['bhcp_psi'], 0)} → {_n(b['bhcp_psi'], 0)} psi (TVD {_n(a['tvd'], 0)} → {_n(b['tvd'], 0)} ft).")
    r = s.get("regression")
    if r:
        m = s.get("metrics") or {}
        out.append(f"Pembandingan dengan ECD terukur sesudah jam mulai: R² {_n(r.get('r2'), 3)} (korelasi r² {_n(r.get('r2_corr'), 3)}), MAE {_n(r.get('mae'), 3)} ppg, "
                   f"bias {_n(r.get('bias'), 3)} ppg, n={r.get('n')}; bila dianggap ECD tetap, MAE {_n(m.get('mae_persist'), 3)} ppg. "
                   "R² bisa rendah walau MAE kecil bila ECD hampir konstan.")
    out += ["Catatan: " + w for w in (s.get("warnings") or [])[:3]]
    out.append("Perlu diverifikasi engineer: rencana operasi, PV/YP, ukuran lubang, dan PPFG sebelum dipakai sebagai acuan.")
    return out


def ecd_test_narrative(s: dict) -> list[str]:
    per = s.get("period") or [None, None]
    out = [f"Uji ECD prediksi vs ECD terukur sumur {s.get('well') or '—'}, {_wib(per[0])} – {_wib(per[1])} WIB, model {s.get('model') or '—'}: "
           f"{s.get('n_points', 0)} titik ECD terukur valid (pompa hidup)."]
    if s.get("empty"):
        return out + [s.get("message") or "Tidak cukup data untuk diuji."]
    tol = s.get("tol") or 0.2
    for k, name in (("model", "ECD ⓥ model murni"), ("live", "ECD ⓥ live (dengan kalibrasi PWD)")):
        m = (s.get("metrics") or {}).get(k) or {}
        out.append(f"{name}: R² {_n(m.get('r2'), 3)} (korelasi r² {_n(m.get('r2_corr'), 3)}), MAE {_n(m.get('mae'), 3)} ppg, RMSE {_n(m.get('rmse'), 3)}, "
                   f"bias {_n(m.get('bias'), 3)} ppg, {_n(m.get('within_tol_pct'), 1)}% titik dalam ±{tol:g} ppg; garis regresi terukur = "
                   f"{_n(m.get('slope'), 3)} × prediksi + {_n(m.get('intercept'), 3)}.")
    yr = s.get("y_range") or [None, None]
    out.append(f"ECD terukur di periode ini {_n(yr[0])}–{_n(yr[1])} ppg (simpangan baku {_n(s.get('y_std'), 3)} ppg)"
               + (f"; {s['n_glitch']} titik ECD terukur > MW + 3 ppg dianggap glitch sensor dan tidak dinilai" if s.get("n_glitch") else "") + ". "
               "R² mengukur seberapa baik prediksi mengikuti naik-turun ECD; bila ECD hampir konstan, R² bisa rendah walau MAE kecil, jadi baca bersama MAE dan bias.")
    d = sorted((x for x in s.get("by_depth") or [] if (x.get("n") or 0) >= 30), key=lambda x: -(x.get("mae") or 0))[:2]
    if d:
        out.append("Interval kedalaman dengan error terbesar: " + "; ".join(f"{x['md_dari']:,}–{x['md_sampai']:,} ft MAE {_n(x.get('mae'), 3)} (bias {_n(x.get('bias'), 3)})" for x in d) + ".")
    out.append("Perlu diverifikasi engineer: titik error besar dicek terhadap kondisi lubang (loss, pack-off, perubahan MW) dan kualitas data PWD.")
    return out


def blackout_narrative(s: dict) -> list[str]:
    from ..core.blackout import METHODS
    well, tol = s.get("well") or "—", s.get("tol") or 0.2
    per = s.get("period") or [None, None]
    m = s.get("metrics") or s.get("overall") or {}
    bo, raw, mw = m.get("bo") or {}, m.get("raw") or {}, m.get("mw") or {}
    mod = s.get("model") or {}
    out = []
    if s.get("mode") == "sweep":
        out.append(f"Uji massal PWD blackout sumur {well}, periode {_wib(per[0])} – {_wib(per[1])} WIB: blackout {_n(s.get('length_h'), 1)} jam "
                   f"dimulai tiap {_n(s.get('step_h'), 1)} jam, {s.get('n_windows', 0)} dari {s.get('n_starts', 0)} jendela bisa dinilai "
                   f"(ada ECD terukur valid). Model {mod.get('name', '—')} ({mod.get('status', '—')}), sumur ini berperan {mod.get('well_role', '—')}.")
    else:
        ev = s.get("event")
        out.append(f"Simulasi PWD blackout sumur {well}: ECD terukur disembunyikan {_wib(per[0])} – {_wib(per[1])} WIB ({_n(s.get('hours'), 1)} jam"
                   + (f", sekitar event {ev.get('category')} {_wib(ev.get('onset'))}" if ev else "") + f"). Model {mod.get('name', '—')} ({mod.get('status', '—')}), "
                   f"sumur ini berperan {mod.get('well_role', '—')}. Data asli tidak diubah.")
    if bo.get("n"):
        out.append(f"{METHODS['bo']}: MAE {_n(bo.get('mae'), 3)} ppg, bias {_n(bo.get('bias'), 3)}, P90 |error| {_n(bo.get('p90'), 3)}, "
                   f"maks {_n(bo.get('max_abs'), 2)} ppg; {_n(bo.get('within_tol_pct'), 1)}% titik dalam ±{tol:g} ppg (n={bo.get('n')}). "
                   f"Pembanding: model mentah MAE {_n(raw.get('mae'), 3)}, ECD = MW MAE {_n(mw.get('mae'), 3)} ppg.")
        if s.get("mode") == "sweep":
            hz = s.get("horizon_min")
            out.append(f"Batas andal (P90 |error| ≤ {tol:g} ppg berturut-turut dari awal blackout): "
                       + (f"{hz} menit." if hz else "tidak tercapai sejak bin pertama."))
            el = s.get("by_elapsed") or []
            if el:
                out.append("Per lama blackout: " + "; ".join(f"{r['bin']} MAE {_n(r.get('mae'), 3)} / P90 {_n(r.get('p90'), 3)}" for r in el) + ".")
        else:
            pk = s.get("peak") or {}
            if pk:
                out.append(f"Puncak ECD terukur {_n(pk.get('measured'))} ppg ({_wib(pk.get('measured_t'))}); ECD ⓥ pada saat itu {_n(pk.get('virtual_at_measured_peak'))} ppg.")
            mg = s.get("margin")
            if mg:
                out.append(f"Margin ke FG minimum: terukur {_n(mg.get('min_up_measured'))} vs ECD ⓥ {_n(mg.get('min_up_virtual'))} ppg; kesesuaian level alert margin "
                           f"{_n(mg.get('level_agree_pct'), 1)}% (alert terlewat {mg.get('alert_missed')} titik, alert palsu {mg.get('alert_false')} titik).")
            out.append(f"Deteksi anomali di jendela: {len(s.get('detections_with_pwd') or [])} dengan PWD vs {len(s.get('detections_blackout') or [])} tanpa PWD.")
    else:
        out.append("Tidak ada ECD terukur valid di jendela untuk dinilai.")
    for c in (s.get("caveats") or [])[:3]:
        out.append("Catatan: " + c)
    out.append("Perlu diverifikasi engineer: jendela yang dinilai mewakili operasi yang relevan (bor/sirkulasi), dan error besar dicek terhadap kondisi lubang.")
    return out


def narrate(summary: dict, use_ai: bool = True) -> tuple[str, str, str | None]:
    """Narasi laporan → (teks, sumber 'ai' | 'template', catatan).
    API key kosong (atau use_ai=False) → templat tanpa AI. API key diisi → AI; bila AI gagal, kembali ke templat."""
    if use_ai and ai_enabled():
        text, err = ai_narrative(summary)
        if text:
            return text, "ai", None
        return template_narrative(summary), "template", f"AI gagal ({err}); memakai narasi otomatis tanpa AI"
    return template_narrative(summary), "template", None if use_ai else "AI dimatikan untuk laporan ini"


SHEET_KEYS = {"detections", "alert_types", "alert_criteria", "scatter", "series", "by_day", "by_depth", "by_state", "metrics_table", "metrics", "methods", "chart", "params", "plan_table", "hourly", "regression", "window"}   # punya sheet sendiri, tidak diulang di Ringkasan


def to_excel(summary: dict, frame: pd.DataFrame | None) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        flat = {k: (json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else v)
                for k, v in summary.items() if k not in SHEET_KEYS}
        rows = [("aplikasi", APP_NAME)] + list(flat.items())
        pd.DataFrame(rows, columns=["item", "nilai"]).to_excel(xw, "Ringkasan", index=False)
        xw.book.properties.creator = xw.book.properties.title = APP_NAME
        if summary.get("alert_types"):
            pd.DataFrame([{"jenis": g["label"], "level_maks": g["level_max"], "ditampilkan": g["shown"], "total": g["total"],
                           **{f"n_{lv}": g["levels"].get(lv, 0) for lv in dt.LEVEL_ORDER},
                           "pertama_wib": _wib(g["first"]), "terakhir_wib": _wib(g["last"]), "md_min": g["md_min"], "md_max": g["md_max"],
                           "dikecualikan": g["excluded"]} for g in summary["alert_types"]]).to_excel(xw, sheet_name="Alert per jenis", index=False)
        if summary.get("alert_criteria"):
            pd.DataFrame([{"jenis": c["label"], "kriteria": c["rule"], "level": c["level"], "tindakan": c["rec"]}
                          for c in summary["alert_criteria"]]).to_excel(xw, sheet_name="Kriteria alert", index=False)
        if summary.get("regression"):
            g = summary["regression"]
            pd.DataFrame([(k, v) for k, v in g.items() if k != "scatter"], columns=["metrik", "nilai"]).to_excel(xw, sheet_name="Regresi R2", index=False)
            pd.DataFrame(g["scatter"], columns=["ecd_ramalan", "ecd_terukur"]).to_excel(xw, sheet_name="Scatter", index=False)
        if summary.get("window"):
            w = summary["window"]
            pd.DataFrame([{"besaran": lb, "satuan": u, "awal": w["start"].get(k), "akhir": w["end"].get(k)} for k, lb, u in WINDOW_ROWS]).to_excel(xw, sheet_name="Hidraulika & window", index=False)
        if summary.get("hourly"):
            pd.DataFrame([{**x, "mulai": _wib(x["mulai"])} for x in summary["hourly"]]).to_excel(xw, sheet_name="Margin per jam", index=False)
        if summary.get("detections"):
            pd.DataFrame(summary["detections"]).to_excel(xw, sheet_name="Deteksi", index=False)
        if summary.get("events"):
            pd.DataFrame(summary["events"]).to_excel(xw, "Event", index=False)
        for key, sheet in (("plan_table", "Rencana operasi"), ("metrics_table", "Metrik per metode"), ("by_elapsed", "Per lama blackout"), ("by_state", "Per state operasi"),
                           ("windows", "Jendela uji massal"), ("detections_with_pwd", "Deteksi dengan PWD"), ("detections_blackout", "Deteksi tanpa PWD"),
                           ("state_table", "Jam per state operasi"), ("by_day", "Per hari"), ("by_depth", "Per interval kedalaman"), ("phase1_daily", "Fase 1 harian (ECD terukur)"), ("phase2_daily", "Fase 2 harian (rathole)"),
                           ("zone_table", "Indikasi per zona"), ("caveats", "Catatan")):
            if summary.get(key):
                v = summary[key]
                (pd.DataFrame(v) if isinstance(v[0], dict) else pd.DataFrame({"catatan": v})).to_excel(xw, sheet[:31], index=False)
        if frame is not None and len(frame) and "ecd_measured" in frame:
            cols = [c for c in ["in_blackout", "state", "bit_depth", "hole_depth", "flow_in", "spp", "mw", "ecd_measured", "ecd_pred",
                                "ecd_lo", "ecd_hi", "ecd_live", "ecd_model", "cal_offset", "error", "fg_bit", "lower_bit"] if c in frame]
            out = frame[cols].rename(columns={"ecd_measured": "ecd_terukur", "ecd_pred": "ecd_v_blackout", "ecd_live": "ecd_v_normal",
                                              "ecd_model": "ecd_v_mentah", "error": "error_ecd_v_minus_terukur"}).copy()
            out.index = out.index.tz_convert(get_settings().display_tz).tz_localize(None)
            out.to_excel(xw, "Data", index_label="waktu (WIB)")
        elif frame is not None and summary.get("kind") == "forecast":
            out = frame.copy()
            out.index = out.index.tz_convert(get_settings().display_tz).tz_localize(None)
            out.to_excel(xw, sheet_name="Data", index_label="waktu (WIB)")
        elif frame is not None and len(frame):
            cols = [c for c in ["state", "bit_depth", "hole_depth", "flow_in", "spp", "rpm", "torque", "hookload",
                                "mw", "ecd", "ecd_pred", "ecd_lo", "ecd_hi", "fg_bit", "lower_bit",
                                "margin_up_bit", "margin_low", "level", "reason"] if c in frame]
            out = frame[cols].copy()
            out.index = out.index.tz_convert(get_settings().display_tz).tz_localize(None)
            out.to_excel(xw, "Data", index_label="waktu (WIB)")
    return buf.getvalue()
