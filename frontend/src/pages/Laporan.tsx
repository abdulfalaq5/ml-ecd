import { useMemo, useState } from "react";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { ft, n, wib } from "../lib/fmt";
import { AX, EChart, Err, Kpi, Level, TIP } from "../components/ui";
import { lang, t } from "../lib/i18n";
import { forecastChart, ForecastScatter } from "./Ramalan";
import { ForecastNumbers, ForecastText, WindowChart } from "../components/forecast";
import { Logo } from "../components/Logo";

export default function Laporan() {
  const { wells, wellId, can } = useApp();
  const list = useFetch<any>(() => api.get("/reports"), []);
  const sys = useFetch<any>(() => api.get("/settings/system/info"), []);
  const [f, setF] = useState<any>({ kind: "daily", well_id: wellId, t0: "", t1: "", ai: true });
  const [minLevel, setMinLevel] = useState("ADVISORY");
  const [excl, setExcl] = useState<string[]>([]);
  const withAlerts = f.kind === "daily" || f.kind === "event";
  const aiOn = !!sys.data?.ai_enabled;
  const [sel, setSel] = useState<any | null>(null);
  const [busy, setBusy] = useState(false); const [msg, setMsg] = useState<string | null>(null);
  const [narr, setNarr] = useState("");
  const create = async () => {
    setBusy(true); setMsg(null);
    try { const r = await api.post("/reports", { ...f, lang, well_id: f.kind === "model" ? null : f.well_id, ...(withAlerts ? { params: { alerts: { min_level: minLevel, exclude: excl } } } : {}) }); setSel(r); setNarr(r.narrative); list.reload(); } catch (e: any) { setMsg(e.message); } finally { setBusy(false); }
  };
  const open = async (id: number) => { const r = await api.get(`/reports/${id}`); setSel(r); setNarr(r.narrative); };
  const saveNarr = async (ai: boolean) => { setBusy(true); try { const r = await api.post(`/reports/${sel.id}/narrative`, { narrative: narr, ai, lang }); setSel(r); setNarr(r.narrative); } catch (e: any) { setMsg(e.message); } finally { setBusy(false); } };
  const s = sel?.summary || {};
  const kinds = list.data?.kinds || {};
  return (
    <>
      <div className="top"><h1>{t("Laporan")}</h1><span className="muted small">{t("harian · event/studi kasus · evaluasi model · QC data")}</span></div>
      <Err e={msg} />
      <div className="grid lap-grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1.6fr)", alignItems: "start" }}>
        <div className="grid no-print">
          <div className="card">
            <h3>{t("Buat laporan")}</h3>
            <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)" }}>
              <label className="f">{t("Jenis")}<select style={{ minWidth: 0, width: "100%" }} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{Object.entries(kinds).filter(([k]) => k !== "forecast").map(([k, l]: any) => <option key={k} value={k}>{t(l)}</option>)}</select></label>
              <label className="f">{t("Sumur")}<select value={f.well_id ?? ""} disabled={f.kind === "model"} onChange={(e) => setF({ ...f, well_id: Number(e.target.value) })}>{wells.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></label>
              <label className="f">{t("Dari (WIB)")}<input type="datetime-local" value={f.t0} onChange={(e) => setF({ ...f, t0: e.target.value })} /></label>
              <label className="f">{t("Sampai (WIB)")}<input type="datetime-local" value={f.t1} onChange={(e) => setF({ ...f, t1: e.target.value })} /></label>
            </div>
            {withAlerts && (
              <div className="alert-filter" style={{ margin: "10px 0 4px" }}>
                <div className="small"><b>{t("Kriteria alert di laporan")}</b></div>
                <label className="f" style={{ maxWidth: 260 }}>{t("Level minimum")}
                  <select value={minLevel} onChange={(e) => setMinLevel(e.target.value)}>
                    <option value="ADVISORY">{t("Semua (ADVISORY ke atas)")}</option>
                    <option value="WARNING">{t("WARNING ke atas")}</option>
                    <option value="CRITICAL">{t("CRITICAL saja")}</option>
                  </select></label>
                <div className="small muted" style={{ margin: "6px 0 2px" }}>{t("Jenis alert yang dimasukkan:")}</div>
                <div className="grid small" style={{ gridTemplateColumns: "1fr 1fr", gap: "2px 10px" }}>
                  {(list.data?.alert_types || []).map((a: any) => (
                    <label key={a.key} className="row" style={{ gap: 6 }}>
                      <input type="checkbox" checked={!excl.includes(a.key)}
                        onChange={(e) => setExcl(e.target.checked ? excl.filter((k) => k !== a.key) : [...excl, a.key])} />{t(a.label)}
                    </label>))}
                </div>
                <div className="small muted" style={{ marginTop: 4 }}>{t("Alert yang tidak masuk kriteria tetap dihitung di tabel ringkasan (kolom total), tapi tidak dirinci.")}</div>
              </div>
            )}
            {aiOn ? (
              <label className="row small" style={{ margin: "8px 0" }}><input type="checkbox" checked={f.ai} onChange={(e) => setF({ ...f, ai: e.target.checked })} />{t("Narasi dibantu AI")}{" "}<span className="muted">({sys.data?.ai_model})</span>{!f.ai && <span className="muted">{" "}{t("— dimatikan: narasi otomatis tanpa AI")}</span>}</label>
            ) : (
              <div className="small muted" style={{ margin: "8px 0" }}><NarrBadge src="template" />{" "}{t("Narasi dibuat otomatis")}{" "}<b>{t("tanpa AI")}</b>{" "}{t("dari angka laporan. Isi")}{" "}<span className="mono">{t("ANTHROPIC_API_KEY")}</span>{" "}{t("di")}{" "}<span className="mono">{t(".env")}</span>{" "}{t("agar narasi dibantu AI.")}</div>
            )}
            <button className="pri" disabled={busy || !can("report")} onClick={create}>{busy ? t("Memproses…") : t("Buat laporan")}</button>
            <p className="note">{t("Kosongkan periode = 1 jam terakhir data. Narasi selalu dibuat otomatis: dengan AI bila API key diisi (AI hanya menerima ringkasan angka, bukan data mentah), tanpa AI bila tidak. Narasi wajib direview engineer.")}</p>
          </div>
          <div className="card">
            <h3>{t("Arsip")}</h3>
            <table><tbody>{list.data?.items.map((r: any) => (
              <tr key={r.id} className="click" onClick={() => open(r.id)} style={{ background: sel?.id === r.id ? "#EAF1FA" : undefined }}>
                <td>{r.title}<div className="muted small">{r.period_start ? `${wib(r.period_start, true)} → ${wib(r.period_end, true)}` : t("periode default")}</div></td>
                <td className="small muted">{wib(r.created_at, true)}<br />{r.created_by}</td>
              </tr>
            ))}</tbody></table>
          </div>
        </div>
        {sel ? (
          <div className="card" id="print">
            <div style={{ marginBottom: 6 }}><Logo size={14} gap={6} /></div>
            <div className="row"><h3 style={{ margin: 0 }}>{sel.title}</h3><span className="sp" />
              <span className="no-print row"><button onClick={() => api.download(`/reports/${sel.id}/xlsx`, `laporan_${sel.kind}_${sel.id}.xlsx`)}>{t("Unduh Excel")}</button>
              <button onClick={() => window.print()}>{t("Cetak / PDF")}</button>
              {can("report_delete") && <button className="danger" onClick={async () => { await api.del(`/reports/${sel.id}`); setSel(null); list.reload(); }}>{t("Hapus")}</button>}</span>
            </div>
            <div className="muted small" style={{ margin: "6px 0 12px" }}>{s.period?.[0] ? `${wib(s.period[0], true)} → ${wib(s.period[1], true)}` : t("periode default")}{" "}{t("· dibuat")}{" "}{sel.created_by} {wib(sel.created_at, true)}</div>
            {(sel.kind === "daily" || sel.kind === "event") && (<>
              <div className="kpis">
                <Kpi l={t("ECD rata-rata ({p0})", { p0: s.ecd_source || "—" })} v={n(s.ecd_mean)} s={t("maks {p0} ppg", { p0: n(s.ecd_max) })} color="#E8710A" />
                <Kpi l={t("Margin ke FG min")} v={n(s.margin_up_min)} /><Kpi l={t("Margin ke PP min")} v={n(s.margin_low_min)} />
                <Kpi l={t("Durasi data")} v={`${s.data_minutes ?? 0} mnt`} s={s.model || t("tanpa model")} />
              </div>
              <div className="row small" style={{ marginBottom: 10 }}>{Object.entries(s.level_minutes || {}).map(([k, v]: any) => <span key={k} className="row" style={{ gap: 4 }}><Level v={k} />{v}{" "}{t("mnt")}</span>)}</div>
              {s.state_table ? (<>
                <h3 style={{ marginTop: 4 }}>{t("Jam per state operasi")}</h3>
                <table><thead><tr><th>{t("State")}</th><th>{t("Operasi")}</th><th>{t("Pompa")}</th><th>{t("Aturan (data surface)")}</th><th>{t("Jam")}</th><th>%</th><th>{t("Jam ECD terukur")}</th></tr></thead>
                  <tbody>{s.state_table.filter((r: any) => r.jam != null).map((r: any, i: number) => <tr key={i}><td className="mono">{r.state}</td><td>{r.operasi}</td><td>{r.pompa}</td><td className="small muted">{r.aturan}</td><td className="mono">{n(r.jam, 1)}</td><td className="mono">{n(r.persen, 1)}</td><td className="mono">{n(r.jam_ecd_terukur, 1)}</td></tr>)}</tbody></table>
                <div className="small muted" style={{ margin: "4px 0 10px" }}>{s.state_table.find((r: any) => r.jam == null)?.operasi}</div>
              </>) : <div className="row small muted" style={{ marginBottom: 10 }}>{t("State:")}{" "}{Object.entries(s.state_minutes || {}).map(([k, v]: any) => t("{p0} {p1} mnt", { p0: k, p1: v })).join(" · ")}</div>}
              <div className="small muted">{t("PPFG:")}{" "}{s.ppfg}</div>
              <AlertSection s={s} />
              {s.events?.length > 0 && (<><h3 style={{ marginTop: 12 }}>{t("Event tercatat")}</h3>
                <table><tbody>{s.events.map((e: any, i: number) => <tr key={i}><td className="mono">{wib(e.onset, true)}</td><td>{e.category}</td><td>{e.review}</td></tr>)}</tbody></table></>)}
            </>)}
            {sel.kind === "rathole" && (<>
              {s.message && <div className="note">{s.message}</div>}
              {s.rathole && <div className="small" style={{ marginBottom: 8 }}>{t("Zona rathole")}{" "}<b>{ft(s.rathole.top_md)}–{ft(s.rathole.base_md)}{" "}{t("ft")}</b> ({n(s.rathole.length_ft, 0)}{" "}{t("ft) sejak")}{" "}{wib(s.rathole.since, true)}{" "}{t("· section")}{" "}{s.well_section || "—"}{" "}{t("· model")}{" "}{s.model?.name || "—"} ({s.model?.well_role_in_model})</div>}
              {s.phase1 && <div className="kpis">
                <Kpi l={t("Fase 1 · MAE ECD ⓥ vs terukur")} v={n(s.phase1.mae, 3)} s={t("bias {p0} · n={p1}", { p0: n(s.phase1.bias, 3), p1: s.phase1.n })} />
                <Kpi l={t("Fase 1 · di kedalaman rathole")} v={n(s.phase1.in_rathole_depth?.mae, 3)} s={t("bias {p0}", { p0: n(s.phase1.in_rathole_depth?.bias, 3) })} />
                <Kpi l={t("Fase 2 · jam pompa di rathole")} v={n((s.phase2?.rathole_pump_minutes || 0) / 60, 1)} s={t("dari {p0} jam pompa", { p0: n((s.phase2?.pump_minutes || 0) / 60, 1) })} />
                <Kpi l={t("Fase 2 · ECD ⓥ median")} v={n(s.phase2?.ecd_pred_med)} s={t("maks {p0} ppg", { p0: n(s.phase2?.ecd_pred_max) })} color="#E8710A" />
              </div>}
              {s.zone_table?.length > 0 && <table><thead><tr><th>{t("Indikasi (fase 2)")}</th><th>{t("Rathole")}</th><th>{t("Atas shoe")}</th><th>{t("Bawah rathole")}</th></tr></thead>
                <tbody>{s.zone_table.map((z: any) => <tr key={z.label}><td>{z.label}</td><td className="mono"><b>{z.rathole}</b></td><td className="mono">{z.atas_shoe}</td><td className="mono">{z.bawah_rathole}</td></tr>)}</tbody></table>}
              {s.caveats?.length > 0 && <><h3 style={{ marginTop: 12 }}>{t("Catatan")}</h3><ul className="small">{s.caveats.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></>}
              <div className="small muted">{t("Detail harian fase 1 & 2 ada di file Excel dan di halaman Studi Kasus Rathole.")}</div>
            </>)}
            {sel.kind === "blackout" && <BlackoutReport s={s} />}
            {sel.kind === "forecast" && <ForecastReport s={s} />}
            {sel.kind === "ecd_test" && <EcdTestReport s={s} />}
            {sel.kind === "model" && s.model && (
              <div className="small"><b>{s.model.name}</b> ({s.model.status}{t(") · train")}{" "}{s.model.train_wells?.join(", ")}{" "}{t("· blind")}{" "}{s.model.blind_wells?.join(", ") || "—"}
                <pre className="mono small" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(s.model.metrics?.experiments?.[s.model.metrics?.chosen]?.blind || s.model.metrics?.experiments?.[s.model.metrics?.chosen]?.lowo, null, 2)}</pre></div>
            )}
            {sel.kind === "qc" && (
              <table><thead><tr><th>{t("File")}</th><th>{t("Rec")}</th><th>{t("Baris")}</th><th>{t("Temuan")}</th></tr></thead>
                <tbody>{(s.files || []).map((x: any, i: number) => <tr key={i}><td className="small">{x.file}</td><td>{x.record} {x.basis}</td><td className="mono">{x.rows}</td><td className="small">{(x.qc || []).filter((q: any) => q.level !== "ok").map((q: any) => q.title).join("; ") || "ok"}</td></tr>)}</tbody></table>
            )}
            <div className="row" style={{ marginTop: 14 }}><h3 style={{ margin: 0 }}>{t("Narasi")}</h3><NarrBadge src={s.narrative_source} /></div>
            {s.narrative_note && <div className="note" style={{ margin: "6px 0" }}>{s.narrative_note}</div>}
            <div className="print-only" style={{ whiteSpace: "pre-wrap" }}>{narr}</div>
            <textarea className="no-print" value={narr} onChange={(e) => setNarr(e.target.value)} placeholder={t("Tulis ringkasan / kesimpulan engineer…")} style={{ minHeight: 140, height: Math.min(420, 60 + 22 * (narr || "").split("\n").reduce((a: number, l: string) => a + Math.ceil((l.length || 1) / 110), 0)) }} />
            <div className="row no-print" style={{ marginTop: 6 }}>
              <button onClick={() => saveNarr(false)} disabled={busy}>{t("Simpan narasi")}</button>
              <button onClick={() => saveNarr(true)} disabled={busy} title={aiOn ? t("Narasi baru dibuat AI dari ringkasan angka") : t("Narasi baru dibuat otomatis tanpa AI")}>{busy ? t("Memproses…") : aiOn ? t("Buat ulang narasi (AI)") : t("Buat ulang narasi otomatis")}</button>
            </div>
          </div>
        ) : <div className="card empty">{t("Pilih laporan dari arsip atau buat baru.")}</div>}
      </div>
    </>
  );
}

const BO_METHOD: Record<string, string> = {
  bo: t("ECD ⓥ blackout (kalibrasi beku)"), raw: t("Model mentah (tanpa kalibrasi PWD)"),
  mw: t("ECD = MW (tanpa model)"), live: t("ECD ⓥ normal (dengan PWD, acuan)"),
};

/** Laporan uji metrik ECD ⓥ (simulasi PWD blackout): satu jendela atau uji massal. */
function BlackoutReport({ s }: { s: any }) {
  const m = s.metrics || s.overall || {};
  const bo = m.bo || {};
  const tol = s.tol ?? 0.2;
  const bin = (a: number, b?: number | null) => {
    const f = (x: number) => (x < 60 ? t("{p0} mnt", { p0: x }) : t("{p0} jam", { p0: x / 60 }));
    return b == null ? t("> {p0}", { p0: f(a) }) : `${a ? f(a) : "0"}–${f(b)}`;
  };
  const next: Record<number, number> = { 0: 15, 15: 30, 30: 60, 60: 120, 120: 240, 240: 360, 360: 720 };
  return (<>
    <div className="small" style={{ marginBottom: 8 }}>
      {s.mode === "sweep" ? t("Uji massal: blackout {p0} jam, mulai tiap {p1} jam · {p2}/{p3} jendela dinilai", { p0: s.length_h, p1: s.step_h, p2: s.n_windows, p3: s.n_starts })
        : t("Satu jendela blackout {p0} jam", { p0: n(s.hours, 1) })}
      {s.event && <> · {t("event")} <b>{s.event.category}</b> {wib(s.event.onset, true)}</>}
      {" "}· {t("model")} {s.model?.name} ({s.model?.status}, {t("sumur ini")}: {s.model?.well_role})
    </div>
    {bo.n > 0 && <div className="kpis">
      {s.mode === "sweep" && <Kpi l={t("Batas andal ECD ⓥ tanpa PWD")} v={s.horizon_min ? bin(0, s.horizon_min).replace(/^0–/, "") : t("tidak tercapai")} s={t("P90 |error| ≤ {p0} ppg", { p0: tol })} color="#E8710A" />}
      <Kpi l={t("MAE ECD ⓥ blackout")} v={n(bo.mae, 3)} s={t("model mentah {p0} · MW saja {p1}", { p0: n(m.raw?.mae, 3), p1: n(m.mw?.mae, 3) })} />
      <Kpi l={t("Bias")} v={n(bo.bias, 3)} s={t("P90 {p0} · maks {p1}", { p0: n(bo.p90, 3), p1: n(bo.max_abs, 2) })} />
      <Kpi l={t("Dalam ±{p0} ppg", { p0: tol })} v={`${n(bo.within_tol_pct, 1)}%`} s={t("n = {p0} titik", { p0: bo.n })} />
    </div>}
    <table><thead><tr><th>{t("Metode")}</th><th>n</th><th>MAE</th><th>RMSE</th><th>{t("Bias")}</th><th>P90</th><th>{t("Maks |error|")}</th><th>±{tol}</th></tr></thead>
      <tbody>{["bo", "raw", "mw", "live"].filter((k) => m[k]?.n).map((k) => <tr key={k}><td>{BO_METHOD[k]}</td><td className="mono">{m[k].n}</td><td className="mono">{n(m[k].mae, 3)}</td><td className="mono">{n(m[k].rmse, 3)}</td><td className="mono">{n(m[k].bias, 3)}</td><td className="mono">{n(m[k].p90, 3)}</td><td className="mono">{n(m[k].max_abs, 2)}</td><td className="mono">{n(m[k].within_tol_pct, 1)}%</td></tr>)}</tbody></table>
    {s.by_elapsed?.length > 0 && (<><h3 style={{ marginTop: 12 }}>{t("Per lama blackout")}</h3>
      <table><thead><tr><th>{t("Sejak awal blackout")}</th><th>n</th><th>MAE</th><th>{t("Bias")}</th><th>P90</th><th>±{tol}</th><th>{t("MAE model mentah")}</th><th>{t("MAE MW saja")}</th></tr></thead>
        <tbody>{s.by_elapsed.map((r: any) => <tr key={r.from_min}><td>{bin(r.from_min, r.to_min !== undefined ? r.to_min : next[r.from_min])}</td><td className="mono">{r.n}</td><td className="mono">{n(r.mae, 3)}</td><td className="mono">{n(r.bias, 3)}</td><td className="mono" style={{ color: r.p90 > tol ? "#B42318" : undefined }}>{n(r.p90, 3)}</td><td className="mono">{n(r.within_tol_pct, 1)}%</td><td className="mono">{n(r.mae_raw, 3)}</td><td className="mono">{n(r.mae_mw, 3)}</td></tr>)}</tbody></table></>)}
    {s.margin && <div className="small" style={{ marginTop: 8 }}>{t("Margin ke FG minimum terukur / ECD ⓥ: {p0} / {p1} ppg · level alert sama {p2}% · terlewat {p3}, palsu {p4} titik", { p0: n(s.margin.min_up_measured), p1: n(s.margin.min_up_virtual), p2: n(s.margin.level_agree_pct, 1), p3: s.margin.alert_missed, p4: s.margin.alert_false })}</div>}
    {s.mode !== "sweep" && <div className="small" style={{ marginTop: 4 }}>{t("Deteksi anomali di jendela: {p0} dengan PWD vs {p1} tanpa PWD", { p0: (s.detections_with_pwd || []).length, p1: (s.detections_blackout || []).length })}</div>}
    {s.caveats?.length > 0 && <><h3 style={{ marginTop: 12 }}>{t("Catatan")}</h3><ul className="small">{s.caveats.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></>}
    <div className="small muted">{t("Detail per state, per jendela, deteksi, dan data per waktu ada di file Excel dan di halaman Simulasi PWD Blackout.")}</div>
  </>);
}

/** Sumber narasi laporan: AI / otomatis tanpa AI / ditulis manual. */
function NarrBadge({ src }: { src?: string }) {
  if (!src) return null;
  const m: Record<string, [string, string, string]> = {
    ai: [t("Dibantu AI"), "#F1ECFB", "#5B34B0"], template: [t("Otomatis tanpa AI"), "#EEF1F5", "#3A4552"], manual: [t("Ditulis manual"), "#E8F5EE", "#146C3E"],
  };
  const [l, bg, c] = m[src] || [src, "#EEF1F5", "#3A4552"];
  return <span className="lvl" style={{ background: bg, color: c, border: `1px solid ${c}33` }}>{l}</span>;
}


/** Alert di laporan: kriteria yang dipakai, ringkasan per jenis, kriteria tiap jenis, lalu detail (dilipat). */
function AlertSection({ s }: { s: any }) {
  const [open, setOpen] = useState(false);
  const det: any[] = s.detections || [];
  const types: any[] = s.alert_types;
  if (!types) {   // laporan lama (sebelum ringkasan per jenis)
    return (<>
      <h3 style={{ marginTop: 12 }}>{t("Deteksi (")}{det.length})</h3>
      <DetTable det={det} />
    </>);
  }
  const af = s.alert_filter || {};
  const lvlTxt: Record<string, string> = { ADVISORY: t("semua level"), WARNING: t("WARNING ke atas"), CRITICAL: t("CRITICAL saja") };
  return (<>
    <h3 style={{ marginTop: 12 }}>{t("Alert")}{" "}<span className="muted small">{t("{p0} ditampilkan dari {p1} terdeteksi", { p0: s.detections_shown, p1: s.detections_total })}</span></h3>
    <div className="small" style={{ marginBottom: 6 }}>
      {t("Kriteria laporan:")}{" "}<b>{lvlTxt[af.min_level] || af.min_level}</b>
      {af.exclude_labels?.length ? <>{" · "}{t("tanpa")}{" "}<b>{af.exclude_labels.map((l: string) => t(l)).join(", ")}</b></> : null}
      {s.detections_hidden ? <span className="muted">{" · "}{t("{p0} alert lain tidak dirinci", { p0: s.detections_hidden })}</span> : null}
    </div>
    {types.length === 0 ? <div className="small muted">{t("Tidak ada alert terdeteksi pada periode ini.")}</div> : (
      <table><thead><tr><th>{t("Jenis alert")}</th><th>{t("Level maks")}</th><th>{t("Ditampilkan")}</th><th>{t("Total")}</th><th>{t("Pertama → terakhir (WIB)")}</th><th>{t("MD (ft)")}</th></tr></thead>
        <tbody>{types.map((g: any) => (
          <tr key={g.detector} style={{ opacity: g.shown ? 1 : 0.55 }}>
            <td>{t(g.label)}{g.excluded ? <span className="muted small">{" "}{t("(dikecualikan)")}</span> : null}</td>
            <td><Level v={g.level_max} /></td><td className="mono"><b>{g.shown}</b></td><td className="mono">{g.total}</td>
            <td className="mono small">{g.first ? `${wib(g.first, true)} → ${wib(g.last, true)}` : "—"}</td>
            <td className="mono small">{g.md_min != null ? (Math.round(g.md_min) === Math.round(g.md_max) ? Math.round(g.md_min) : `${Math.round(g.md_min)}–${Math.round(g.md_max)}`) : "—"}</td>
          </tr>))}</tbody></table>)}
    {s.alert_criteria?.length > 0 && (<>
      <h3 style={{ marginTop: 12 }}>{t("Kriteria tiap jenis alert")}</h3>
      <table className="small"><thead><tr><th>{t("Jenis")}</th><th>{t("Muncul bila")}</th><th>{t("Level")}</th><th>{t("Tindakan")}</th></tr></thead>
        <tbody>{s.alert_criteria.map((c: any) => <tr key={c.detector}><td>{t(c.label)}</td><td>{c.rule}</td><td>{c.level}</td><td className="muted">{c.rec}</td></tr>)}</tbody></table>
      <div className="small muted" style={{ marginTop: 2 }}>{t("Ambang sesuai Pengaturan saat laporan dibuat (S · Pengaturan → parameter detektor).")}</div>
    </>)}
    {det.length > 0 && (<>
      <button className="no-print" style={{ marginTop: 10 }} onClick={() => setOpen(!open)}>{open ? t("Sembunyikan detail") : t("Tampilkan detail ({p0} alert)", { p0: det.length })}</button>
      {open && <DetTable det={det} />}
      {s.detections_truncated && <div className="small muted">{t("Detail dipotong; daftar lengkap di file Excel.")}</div>}
    </>)}
  </>);
}

function DetTable({ det }: { det: any[] }) {
  return (
    <table><thead><tr><th>{t("Waktu")}</th><th>{t("Level")}</th><th>{t("Indikator")}</th><th>{t("MD")}</th></tr></thead>
      <tbody>{det.map((d: any, i: number) => <tr key={i}><td className="mono">{wib(d.start, true)}</td><td><Level v={d.level} /></td><td>{t(d.label)}</td><td className="mono">{d.md ? Math.round(d.md) : "—"}</td></tr>)}</tbody></table>
  );
}

/** Laporan ECD Forecast (klien d, e): rencana, grafik, margin per jam, regresi ramalan vs terukur. Dibuat dari halaman ECD Forecast. */
function ForecastReport({ s }: { s: any }) {
  const fc = s.forecast || {}, g = s.regression, m = s.metrics;
  const opt = useMemo(() => s.chart && forecastChart(s.chart), [s]);
  const v = (x: any, d = 0) => (x == null ? <span className="muted">—</span> : n(x, d));
  return (<>
    <div className="small" style={{ marginBottom: 8 }}>{t("Jam mulai")} <b>{wib(s.t_cut, true)}</b> · {t("Model:")} {s.model || "—"} · PPFG {s.ppfg ? `v${s.ppfg.version} (${s.ppfg.status})` : "—"}{s.hydraulics && <> · {t("String:")} {s.hydraulics.preset}</>}</div>
    {s.ppfg && s.ppfg.status !== "approved" && <div className="note">{t("PPFG belum approved: margin hanya untuk uji coba.")}</div>}
    {(s.warnings || []).map((w: string, i: number) => <div key={i} className="note">⚠ {w}</div>)}
    <div className="kpis">
      <Kpi l={t("ECD sirkulasi tertinggi")} v={n(fc.ecd_circ_max?.ecd)} s={fc.ecd_circ_max && t("{p0} · {p1} ft", { p0: wib(fc.ecd_circ_max.time), p1: ft(fc.ecd_circ_max.md) })} color="#E8710A" />
      <Kpi l={t("Margin terkecil")} v={n(fc.margin_min?.margin)} s={fc.margin_min && t("{p0} · {p1} · {p2} ft", { p0: t(fc.margin_min.kind), p1: wib(fc.margin_min.time), p2: ft(fc.margin_min.md) })} />
      <Kpi l={t("Akhir rencana")} v={`${ft(fc.md_end)} ft`} s={t("{p0} · {p1} sambung pipa{p2}", { p0: wib(fc.end, true), p1: fc.connections, p2: "" })} />
      {g && <Kpi l={t("R² ramalan vs terukur")} v={n(g.r2, 3)} s={t("MAE {p0} · \"ECD tetap\" {p1} ppg", { p0: n(m?.mae, 3), p1: n(m?.mae_persist, 3) })} color="#7C4DD8" />}
    </div>
    {s.window && <div style={{ margin: "12px 0" }}><ForecastNumbers w={s.window} spp={s.spp_last} last={s.ecd_last} /></div>}
    {s.window && s.chart?.profile && <><h3>{t("Mud weight window")}</h3><WindowChart profile={s.chart.profile} timeline={s.chart.timeline} window={s.window} history={s.chart.history} actual={s.chart.actual} offset={s.chart.pwd_offset?.ft ?? 0} pwd={s.chart.pwd_depth} tCut={s.chart.t_cut} height={460} /></>}
    <h3>{t("Rencana operasi")}</h3>
    <table><thead><tr><th>#</th><th>{t("Operasi")}</th><th>{t("Jam")}</th><th>{t("Target MD (ft)")}</th><th>{t("Flow (gpm)")}</th><th>{t("RPM")}</th><th>{t("WOB (klb)")}</th><th>{t("ROP (ft/jam)")}</th><th>{t("MW (ppg)")}</th></tr></thead>
      <tbody>{(s.plan_table || []).map((r: any) => <tr key={r.no}><td>{r.no}</td><td>{t(r.operasi)}</td><td className="mono">{v(r.jam, 1)}</td><td className="mono">{v(r.target_md_ft)}</td><td className="mono">{v(r.flow_gpm)}</td><td className="mono">{v(r.rpm)}</td><td className="mono">{v(r.wob_klb, 1)}</td><td className="mono">{v(r.rop_ft_jam)}</td><td className="mono">{v(r.mw_ppg, 2)}</td></tr>)}</tbody></table>
    <div className="small muted">{t("Kosong = nilai segmen sebelumnya; awal = acuan 1 jam terakhir (flow {p0} gpm, RPM {p1}, WOB {p2} klb, MW {p3} ppg).", { p0: n(s.reference?.flow, 0), p1: n(s.reference?.rpm, 0), p2: n(s.reference?.wob, 1), p3: n(s.reference?.mw) })}</div>
    <h3 style={{ marginTop: 12 }}>{t("Grafik ramalan")}</h3>
    {opt && <EChart option={opt} height={620} />}
    <h3 style={{ marginTop: 12 }}>{t("Margin per jam")}</h3>
    <table><thead><tr><th>{t("Jam ke-")}</th><th>{t("Mulai (WIB)")}</th><th>{t("MD akhir (ft)")}</th><th>{t("ECD maks")}</th><th>MW</th><th>{t("FG min open hole")}</th><th>{t("Margin terkecil")}</th><th>{t("Level")}</th></tr></thead>
      <tbody>{(s.hourly || []).map((r: any) => <tr key={r.jam_ke}><td>{r.jam_ke}</td><td className="mono small">{wib(r.mulai, true)}</td><td className="mono">{ft(r.md_akhir)}</td><td className="mono">{v(r.ecd_maks, 2)}</td><td className="mono">{v(r.mw, 2)}</td><td className="mono">{v(r.fg_min_oh, 2)}</td><td className="mono">{v(r.margin_min, 2)}{r.margin_ke && <span className="muted small"> {t(r.margin_ke)}</span>}</td><td>{r.level && <Level v={r.level} />}</td></tr>)}</tbody></table>
    {g ? <><h3 style={{ marginTop: 12 }}>{t("Regresi ramalan vs ECD terukur")}</h3><div style={{ maxWidth: 520 }}><ForecastScatter g={g} height={360} /></div></>
      : <p className="note">{t("Regresi R² muncul bila ramalan dibuat di jam yang sudah punya data sesudahnya dan \"Buka data asli\" sudah diklik sebelum menyimpan laporan.")}</p>}
    {s.window && <div style={{ marginTop: 12 }}><ForecastText f={{ well: s.well, window: s.window, summary: fc, reference: s.reference, model: s.model, ppfg: s.ppfg, spp_last: s.spp_last }} /></div>}
  </>);
}

/** Uji regresi ECD prediksi vs terukur (klien 10 Des, "seperti T&D"): R², MAE, bias; scatter & tren. */
// klien 19 Des: kategori akurasi (sama dengan accuracy_grade di backend/app/reports/report.py)
const GRADE: Record<string, [string, string, string]> = { good: ["Baik", "#1E8E3E", "#E6F4EA"], fair: ["Cukup", "#B06000", "#FEF3E0"], poor: ["Perlu perhatian", "#C5221F", "#FCE8E6"] };
function grade(m: any): { g: string; bias: boolean } | null {
  if (!m || m.mae == null) return null;
  const w = m.within_tol_pct ?? 0;
  return { g: m.mae <= 0.2 && w >= 70 ? "good" : m.mae <= 0.4 || w >= 40 ? "fair" : "poor", bias: Math.abs(m.bias ?? 0) > 0.2 };
}
function GradeChip({ m, big }: { m: any; big?: boolean }) {
  const g = grade(m);
  if (!g) return <span className="muted">—</span>;
  const [label, fg, bg] = GRADE[g.g];
  return <span style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
    <span style={{ background: bg, color: fg, border: `1px solid ${fg}`, borderRadius: 10, padding: big ? "1px 10px" : "0 6px", fontWeight: 600, fontSize: big ? 13 : 11, whiteSpace: "nowrap" }}>{t(label)}</span>
    {g.bias && <span className="small" style={{ color: fg, whiteSpace: "nowrap" }}>{(m.bias ?? 0) < 0 ? t("bias rendah") : t("bias tinggi")} {n(m.bias, 2)}</span>}
  </span>;
}

function EcdTestReport({ s }: { s: any }) {
  if (s.empty) return <p className="small">{s.message}</p>;
  const m = s.metrics || {}, a = m.model || {}, l = m.live || {};
  const tol = s.tol ?? 0.2;
  const sc: number[][] = s.scatter || [];
  const lo = Math.floor(Math.min(...sc.flatMap((x) => [x[0], x[1]])) * 10) / 10, hi = Math.ceil(Math.max(...sc.flatMap((x) => [x[0], x[1]])) * 10) / 10;
  const fit = (k: any) => (k.slope != null ? [[lo, k.slope * lo + k.intercept], [hi, k.slope * hi + k.intercept]] : []);
  const scOpt = {
    animation: false, grid: { left: 52, right: 16, top: 30, bottom: 44 }, legend: { top: 0, textStyle: { fontSize: 10 } },
    tooltip: { ...TIP, trigger: "item", formatter: (p: any) => `${p.seriesName}<br/>${t("prediksi")} ${n(p.value[0], 2)} · ${t("terukur")} ${n(p.value[1], 2)} ppg` },
    xAxis: { type: "value", min: lo, max: hi, name: t("ECD prediksi (ppg)"), nameLocation: "middle", nameGap: 26, ...AX },
    yAxis: { type: "value", min: lo, max: hi, name: t("ECD terukur (ppg)"), nameLocation: "middle", nameGap: 36, ...AX },
    series: [
      { name: t("model murni"), type: "scatter", symbolSize: 3, itemStyle: { color: "#7C4DD8", opacity: 0.45 }, data: sc.map((x) => [x[0], x[1]]) },
      { name: t("live (kalibrasi PWD)"), type: "scatter", symbolSize: 3, itemStyle: { color: "#E8710A", opacity: 0.45 }, data: sc.map((x) => [x[2], x[1]]) },
      { name: "1:1", type: "line", showSymbol: false, data: [[lo, lo], [hi, hi]], lineStyle: { color: "#1B2430", type: "dashed", width: 1 } },
      { name: t("regresi model murni"), type: "line", showSymbol: false, data: fit(a), lineStyle: { color: "#7C4DD8", width: 1.5 } },
    ],
  };
  const se = s.series || {};
  const ts = (k: string) => (se.t || []).map((x: string, i: number) => [x, se[k]?.[i] ?? null]);
  const tsOpt = {
    animation: false, grid: { left: 52, right: 16, top: 30, bottom: 40 }, legend: { top: 0, textStyle: { fontSize: 10 } },
    tooltip: { ...TIP, valueFormatter: (v: any) => (v == null ? "—" : n(v, 2)) }, dataZoom: [{ type: "inside" }],
    xAxis: { type: "time", ...AX, axisLabel: { ...AX.axisLabel, formatter: (v: number) => wib(new Date(v).toISOString(), true) } },
    yAxis: { type: "value", scale: true, name: "ppg", ...AX },
    series: [["ecd", t("ECD terukur"), "#1B2430"], ["model", t("model murni"), "#7C4DD8"], ["live", t("live (kalibrasi PWD)"), "#E8710A"], ["mw", "MW", "#2F6FD1"]]
      .filter(([k]) => se[k]).map(([k, name, color]) => ({ name, type: "line", showSymbol: false, connectNulls: false, data: ts(k), lineStyle: { width: k === "ecd" ? 1.6 : 1.1, color }, itemStyle: { color } })),
  };
  const row = (x: any) => <><td className="mono">{x.n}</td><td className="mono"><b>{n(x.r2, 3)}</b></td><td className="mono">{n(x.mae, 3)}</td><td className="mono">{n(x.rmse, 3)}</td><td className="mono">{n(x.bias, 3)}</td><td className="mono">{n(x.within_tol_pct, 1)}%</td><td><GradeChip m={x} /></td></>;
  return (<>
    <div className="small" style={{ marginBottom: 8 }}>{t("Model")} {s.model} · {t("{p0} titik ECD terukur valid (pompa hidup)", { p0: s.n_points })}{s.n_glitch ? <> · {t("{p0} titik glitch (> MW + 3 ppg) tidak dinilai", { p0: s.n_glitch })}</> : null}</div>
    <div className="kpis">
      <Kpi l={t("R² model murni")} v={n(a.r2, 3)} s={t("korelasi r² {p0}", { p0: n(a.r2_corr, 3) })} color="#7C4DD8" />
      <Kpi l={t("R² live (kalibrasi PWD)")} v={n(l.r2, 3)} s={t("korelasi r² {p0}", { p0: n(l.r2_corr, 3) })} color="#E8710A" />
      <Kpi l={t("MAE model / live")} v={`${n(a.mae, 3)} / ${n(l.mae, 3)}`} s={t("bias {p0} / {p1} ppg", { p0: n(a.bias, 3), p1: n(l.bias, 3) })} />
      <Kpi l={t("Dalam ±{p0} ppg", { p0: tol })} v={`${n(a.within_tol_pct, 1)}% / ${n(l.within_tol_pct, 1)}%`} s={t("ECD terukur {p0}–{p1} ppg, sd {p2}", { p0: n(s.y_range?.[0], 2), p1: n(s.y_range?.[1], 2), p2: n(s.y_std, 3) })} />
    </div>
    <div className="row" style={{ gap: 14, flexWrap: "wrap", margin: "2px 0 6px" }}>
      <span className="small"><b>{t("Akurasi model murni:")}</b>{" "}<GradeChip m={a} big /></span>
      <span className="small"><b>{t("Akurasi live:")}</b>{" "}<GradeChip m={l} big /></span>
    </div>
    <p className="small muted" style={{ marginTop: 0 }}>{t("Kategori akurasi: Baik = MAE ≤ 0,2 ppg dan ≥ 70% titik dalam ±0,2; Cukup = MAE ≤ 0,4 ppg atau ≥ 40% titik; selain itu Perlu perhatian. Tanda bias bila prediksi rata-rata meleset > 0,2 ppg ke satu arah. R² tidak dipakai untuk warna (rendah bila ECD hampir konstan).")}</p>
    <div className="grid" style={{ gridTemplateColumns: "minmax(280px, 1fr) 2fr" }}>
      <EChart option={scOpt} height={340} /><EChart option={tsOpt} height={340} />
    </div>
    <table style={{ marginTop: 8 }}><thead><tr><th>{t("Metode")}</th><th>n</th><th>R²</th><th>MAE</th><th>RMSE</th><th>{t("Bias")}</th><th>±{tol}</th><th>{t("Akurasi")}</th><th>{t("Regresi terukur = a·prediksi + b")}</th></tr></thead>
      <tbody>{(s.metrics_table || []).map((x: any) => <tr key={x.metode}><td>{x.metode}</td>{row(x)}<td className="mono">{x.slope != null ? `${n(x.slope, 3)} · ${n(x.intercept, 3)}` : "—"}</td></tr>)}</tbody></table>
    {[["by_day", t("Per hari (model murni)"), "hari"], ["by_depth", t("Per interval kedalaman bit (model murni)"), "md"], ["by_state", t("Per state operasi (model murni)"), "state"]].map(([k, title, c]) => s[k]?.length > 0 && (
      <div key={k}><h3 style={{ marginTop: 12 }}>{title}</h3>
        <table><thead><tr><th>{c === "md" ? t("Interval (ft)") : c === "hari" ? t("Hari (WIB)") : t("State")}</th><th>n</th><th>R²</th><th>MAE</th><th>RMSE</th><th>{t("Bias")}</th><th>±{tol}</th><th>{t("Akurasi")}</th></tr></thead>
          <tbody>{s[k].map((x: any, i: number) => <tr key={i}><td>{c === "md" ? `${ft(x.md_dari)}–${ft(x.md_sampai)}` : x[c]}</td>{row(x)}</tr>)}</tbody></table></div>))}
    <p className="note">{t("R² = 1 − SSE/SST: seberapa baik prediksi mengikuti naik-turun ECD terukur (1 = sempurna, 0 = sama dengan rata-rata, negatif = lebih buruk dari rata-rata, biasanya karena bias). Bila ECD hampir konstan, R² bisa rendah walau MAE kecil. Model murni = kemampuan model tanpa PWD; live = yang tampil di Live Monitor (dikalibrasi ke PWD terakhir).")}</p>
  </>);
}
