/** Simulasi PWD blackout (P10, disetujui klien 29 Nov): ECD terukur disembunyikan di memori pada jendela tertentu,
 * ECD ⓥ berjalan seperti saat PWD mati (kalibrasi beku), lalu dinilai terhadap ECD terukur asli. Data tidak diubah.
 * Tab "Satu jendela" (manual / sekitar event) dan "Uji massal" (blackout tiap N jam → error per lama blackout). */
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { C, ft, n, toLocalInput, wib } from "../lib/fmt";
import { AX, EChart, Err, Kpi, Level, TIP, WellSelect } from "../components/ui";
import { lang, t } from "../lib/i18n";

const METHOD: Record<string, string> = {
  bo: t("ECD ⓥ blackout (kalibrasi beku)"), raw: t("Model mentah (tanpa kalibrasi PWD)"),
  mw: t("ECD = MW (tanpa model)"), live: t("ECD ⓥ normal (dengan PWD, acuan)"),
};
const HID = "#8A96A3";

function binLabel(a: number, b?: number | null) {
  const f = (m: number) => (m < 60 ? t("{p0} mnt", { p0: m }) : t("{p0} jam", { p0: m / 60 }));
  return b == null ? t("> {p0}", { p0: f(a) }) : `${a ? f(a) : "0"}–${f(b)}`;
}

function MetricsTable({ m, keys, tol }: { m: any; keys: string[]; tol: number }) {
  return (
    <table><thead><tr><th>{t("Metode")}</th><th>n</th><th>MAE</th><th>RMSE</th><th>{t("Bias")}</th><th>P50</th><th>P90</th><th>P95</th><th>{t("Maks |error|")}</th><th>±0.1</th><th>±0.2</th><th>±0.3</th><th>{t("Cakupan interval")}</th></tr></thead>
      <tbody>{keys.filter((k) => m?.[k]).map((k) => { const r = m[k]; return (
        <tr key={k} style={{ fontWeight: k === "bo" ? 600 : undefined }}><td>{METHOD[k]}</td><td className="mono">{r.n}</td><td className="mono">{n(r.mae, 3)}</td><td className="mono">{n(r.rmse, 3)}</td>
          <td className="mono">{n(r.bias, 3)}</td><td className="mono">{n(r.p50, 3)}</td><td className="mono">{n(r.p90, 3)}</td><td className="mono">{n(r.p95, 3)}</td><td className="mono">{n(r.max_abs, 2)}</td>
          <td className="mono">{n(r.within_1_pct, 1)}%</td><td className="mono">{n(r.within_2_pct, 1)}%</td><td className="mono">{n(r.within_3_pct, 1)}%</td><td className="mono">{r.coverage_pct != null ? `${n(r.coverage_pct, 1)}%` : "—"}</td></tr>); })}</tbody>
      <tfoot><tr><td colSpan={13} className="small muted">{t("Error = ECD ⓥ − ECD terukur (ppg; negatif = ECD ⓥ lebih rendah). Dinilai hanya titik ECD terukur valid saat pompa hidup, bukan nilai beku. Toleransi utama ±{p0} ppg.", { p0: tol })}</td></tr></tfoot>
    </table>
  );
}

function Caveats({ c }: { c?: string[] }) {
  return c?.length ? <div className="note" style={{ marginTop: 8 }}>{c.map((x, i) => <div key={i}>⚠ {x}</div>)}</div> : null;
}

export default function PwdBlackout() {
  const { wellId, can } = useApp();
  const [tab, setTab] = useState<"one" | "sweep">("one");
  return (
    <>
      <div className="top"><h1>{t("Simulasi PWD Blackout")}</h1><WellSelect /><span className="sp" />
        <span className="row">{(["one", "sweep"] as const).map((k) => <button key={k} className={tab === k ? "pri" : ""} onClick={() => setTab(k)}>{k === "one" ? t("Satu jendela") : t("Uji massal")}</button>)}</span>
      </div>
      <p className="note" style={{ marginTop: 0 }}>{t("ECD terukur (PWD) disembunyikan hanya di memori pada jendela blackout; data di database tidak diubah. ECD ⓥ berjalan seperti saat PWD benar-benar mati: kalibrasi ke PWD membeku pada nilai terakhir sebelum blackout lalu meluruh (±6 jam). ECD terukur asli dipakai sebagai kunci jawaban.")}</p>
      {wellId ? (tab === "one" ? <OneWindow key={wellId} wellId={wellId} canReport={can("report")} /> : <Sweep key={wellId} wellId={wellId} canReport={can("report")} onOpen={() => setTab("one")} />) : <div className="card empty">{t("Pilih sumur.")}</div>}
    </>
  );
}

function SaveReport({ body, disabled }: { body: any; disabled?: boolean }) {
  const [msg, setMsg] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true); setMsg(null);
    try { const r = await api.post("/reports", { ...body, lang }); setMsg(t("Tersimpan di Laporan: {p0}", { p0: r.title })); } catch (e: any) { setMsg(e.message); } finally { setBusy(false); }
  };
  return <span className="row"><button onClick={go} disabled={busy || disabled}>{busy ? t("Memproses…") : t("Simpan sebagai laporan")}</button>{msg && <span className="small muted">{msg}</span>}</span>;
}

/* ------------------------------- satu jendela ------------------------------- */
function OneWindow({ wellId, canReport }: { wellId: number; canReport: boolean }) {
  const evs = useFetch<any[]>(() => api.get("/events", { well_id: wellId }), [wellId]);
  const [mode, setMode] = useState<"manual" | "event">("manual");
  const [f, setF] = useState<any>({ t0: "", t1: "", event_id: "", pre_event_min: 30, post_event_min: 120, pre_min: 60, post_min: 60, tol: 0.2 });
  const [q, setQ] = useState<any | null>(null);
  const { data, err, loading } = useFetch<any>(() => (q ? api.get(`/wells/${wellId}/blackout`, q) : null), [q]);
  useEffect(() => {      // jendela dari uji massal (klik baris)
    const s = sessionStorage.getItem("bo_open");
    if (s) { sessionStorage.removeItem("bo_open"); const o = JSON.parse(s); setMode("manual"); const nf = { ...f, t0: toLocalInput(o.start), t1: toLocalInput(o.end), tol: o.tol ?? f.tol }; setF(nf); setQ(params(nf, "manual")); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const params = (x: any, m: string) => m === "event" ? { event_id: x.event_id, pre_event_min: x.pre_event_min, post_event_min: x.post_event_min, pre_min: x.pre_min, post_min: x.post_min, tol: x.tol }
    : { t0: x.t0, t1: x.t1, pre_min: x.pre_min, post_min: x.post_min, tol: x.tol };
  const run = () => setQ({ ...params(f, mode), _: Date.now() });
  const tol = data?.tol ?? f.tol;
  const bo = data?.metrics?.bo || {};

  const option = useMemo(() => {
    if (!data?.series) return null;
    const s = data.series; const T = s.t;
    const P = (k: string) => T.map((x: string, i: number) => [x, s[k][i]]);
    const vals = ["ecd", "ecd_hidden", "ecd_pred", "ecd_live", "mw"].flatMap((k) => s[k].filter((v: any) => v != null));
    const lo = Math.floor(Math.min(...vals) * 2) / 2 - 0.25, hi = Math.ceil(Math.max(...vals) * 2) / 2 + 0.25;
    const area = { silent: true, itemStyle: { color: "#1B243010" }, data: [[{ xAxis: data.t0, name: t("blackout") }, { xAxis: data.t1 }]], label: { color: "#5B6775", fontSize: 11 } };
    const evLine = data.event ? { symbol: "none", silent: true, lineStyle: { color: "#B42318", type: "solid" }, label: { formatter: data.event.category, color: "#B42318", fontSize: 11 }, data: [{ xAxis: data.event.onset }] } : undefined;
    const time = (i: number, show: boolean) => ({ type: "time", gridIndex: i, ...AX, min: "dataMin", max: "dataMax", axisLabel: { ...AX.axisLabel, show, formatter: (v: number) => wib(new Date(v).toISOString()) } });
    const line = (name: string, k: string, color: string, o: any = {}) => ({ type: "line", name, data: P(k), showSymbol: false, connectNulls: false, lineStyle: { color, width: 1.6, ...o.ls }, itemStyle: { color }, xAxisIndex: o.g ?? 0, yAxisIndex: o.g ?? 0, ...o.x });
    const err = s.err.filter((v: any) => v != null).map(Math.abs);
    const em = Math.max(tol * 2, Math.ceil((err.length ? Math.max(...err) : tol) * 10) / 10 + 0.1);
    return {
      animation: false, backgroundColor: "transparent",
      legend: { top: 0, textStyle: { fontSize: 11, color: "#3A4552" } },
      tooltip: { ...TIP, valueFormatter: (v: any) => (v == null ? "—" : Number(v).toFixed(3)) },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      grid: [{ left: 60, right: 30, top: 44, height: "46%" }, { left: 60, right: 30, top: "64%", height: "15%" }, { left: 60, right: 30, top: "84%", height: "10%" }],
      xAxis: [time(0, false), time(1, false), time(2, true)],
      yAxis: [{ type: "value", gridIndex: 0, ...AX, min: lo, max: hi, name: "ppg" }, { type: "value", gridIndex: 1, ...AX, min: -em, max: em, name: t("error ppg") },
        { type: "value", gridIndex: 2, ...AX, name: t("offset"), scale: true }],
      dataZoom: [{ type: "inside", xAxisIndex: [0, 1, 2] }],
      series: [
        { type: "line", name: "lo", data: P("ecd_lo"), lineStyle: { opacity: 0 }, symbol: "none", stack: "band", silent: true, tooltip: { show: false }, legend: { show: false } },
        { type: "line", name: t("interval ECD ⓥ"), data: T.map((x: string, i: number) => [x, s.ecd_hi[i] != null && s.ecd_lo[i] != null ? s.ecd_hi[i] - s.ecd_lo[i] : null]), lineStyle: { opacity: 0 }, symbol: "none", stack: "band", areaStyle: { color: C.ecd + "26" }, silent: true, tooltip: { show: false } },
        line(t("ECD terukur"), "ecd", "#1B2430", { x: { markArea: area, markLine: evLine } }),
        line(t("ECD terukur (disembunyikan = kunci jawaban)"), "ecd_hidden", HID, { ls: { type: "dotted", width: 2 } }),
        line(t("ECD ⓥ blackout"), "ecd_pred", C.ecd, { ls: { width: 2.2 } }),
        line(t("ECD ⓥ normal (dengan PWD)"), "ecd_live", "#0E9AAE", { ls: { width: 1, type: "dashed" } }),
        line(t("Model mentah"), "ecd_model", "#A88400", { ls: { width: 1, opacity: 0.7 } }),
        line("MW", "mw", C.mw, { ls: { width: 1.2 } }),
        ...(s.fg_bit.some((v: any) => v != null) ? [line("FG bit", "fg_bit", C.fg, { ls: { width: 1.2 } })] : []),
        { ...line(t("Error ECD ⓥ − terukur"), "err", C.ecd, { g: 1 }), type: "scatter", symbolSize: 3, markLine: { symbol: "none", silent: true, lineStyle: { color: "#5B6775", type: "dashed" }, label: { fontSize: 10 }, data: [{ yAxis: tol }, { yAxis: -tol }, { yAxis: 0, lineStyle: { type: "solid", color: "#C9D1DA" }, label: { show: false } }] } },
        line(t("Offset kalibrasi"), "cal_offset", "#7C4DD8", { g: 2 }),
      ],
    };
  }, [data, tol]);

  const detCmp = useMemo(() => {
    if (!data) return [];
    const m: Record<string, { label: string; w: number; b: number; lv: string }> = {};
    for (const [k, list] of [["w", data.detections_with_pwd], ["b", data.detections_blackout]] as const)
      for (const d of list || []) { const r = (m[d.detector] ||= { label: d.label, w: 0, b: 0, lv: d.level }); r[k] += 1; }
    return Object.entries(m).sort((a, b) => b[1].w + b[1].b - a[1].w - a[1].b);
  }, [data]);

  const evList = (evs.data || []).slice().sort((a, b) => b.onset.localeCompare(a.onset));
  return (
    <>
      <Err e={err || evs.err} />
      <div className="card" style={{ marginBottom: 12 }}>
        <div className="row" style={{ marginBottom: 8 }}>
          <span className="small muted">{t("Jendela blackout:")}</span>
          {(["manual", "event"] as const).map((k) => <button key={k} className={mode === k ? "pri" : ""} onClick={() => setMode(k)}>{k === "manual" ? t("Waktu manual") : t("Sekitar event")}</button>)}
        </div>
        <div className="row">
          {mode === "manual" ? (<>
            <label className="f">{t("Awal blackout (WIB)")}<input type="datetime-local" value={f.t0} onChange={(e) => setF({ ...f, t0: e.target.value })} /></label>
            <label className="f">{t("Akhir blackout (WIB)")}<input type="datetime-local" value={f.t1} onChange={(e) => setF({ ...f, t1: e.target.value })} /></label>
          </>) : (<>
            <label className="f" style={{ minWidth: 320 }}>{t("Event")}<select value={f.event_id} onChange={(e) => setF({ ...f, event_id: e.target.value })}>
              <option value="">{t("— pilih event —")}</option>
              {evList.map((e: any) => <option key={e.id} value={e.id}>{wib(e.onset, true)} · {e.category} · {e.review_status}{e.md ? ` · ${ft(e.md)} ft` : ""}</option>)}
            </select></label>
            <label className="f">{t("Mulai sebelum event (mnt)")}<input type="number" min={0} max={720} value={f.pre_event_min} onChange={(e) => setF({ ...f, pre_event_min: Number(e.target.value) })} style={{ width: 90 }} /></label>
            <label className="f">{t("Sampai sesudah event (mnt)")}<input type="number" min={5} max={2880} value={f.post_event_min} onChange={(e) => setF({ ...f, post_event_min: Number(e.target.value) })} style={{ width: 90 }} /></label>
          </>)}
          <label className="f">{t("Tampil sebelum / sesudah (mnt)")}<span className="row"><input type="number" min={0} max={720} value={f.pre_min} onChange={(e) => setF({ ...f, pre_min: Number(e.target.value) })} style={{ width: 70 }} /><input type="number" min={0} max={720} value={f.post_min} onChange={(e) => setF({ ...f, post_min: Number(e.target.value) })} style={{ width: 70 }} /></span></label>
          <label className="f">{t("Toleransi (ppg)")}<input type="number" step={0.05} min={0.05} max={2} value={f.tol} onChange={(e) => setF({ ...f, tol: Number(e.target.value) })} style={{ width: 80 }} /></label>
          <button className="pri" onClick={run} disabled={mode === "manual" ? !f.t0 || !f.t1 : !f.event_id}>{t("Jalankan simulasi")}</button>
          {loading && <span className="muted small">{t("menghitung…")}</span>}
        </div>
        {mode === "event" && evList.length === 0 && <div className="small muted" style={{ marginTop: 6 }}>{t("Belum ada event di sumur ini (catat di Riwayat Event).")}</div>}
      </div>
      {data && (<>
        <div className="row small muted" style={{ marginBottom: 8 }}>
          <span>{t("Blackout")}{" "}<b>{wib(data.t0, true)} → {wib(data.t1, true)}</b> ({n(data.hours, 1)}{" "}{t("jam")})</span>
          <span>· {t("Model")}{" "}{data.model?.name} ({data.model?.status}, {t("sumur ini")}: {data.model?.well_role})</span>
          <span>· {t("Label PWD terakhir sebelum blackout")}: {data.last_label ? wib(data.last_label, true) : "—"} · {t("offset beku")}{" "}{n(data.cal_offset_start, 3)}{" "}{t("ppg")}</span>
          <span>· {t("Pompa hidup")}{" "}{data.pump_minutes}{" "}{t("mnt, ECD terukur dinilai")}{" "}{data.label_minutes}{" "}{t("mnt")}</span>
          <span className="sp" /><SaveReport disabled={!canReport || !bo.n} body={{ kind: "blackout", well_id: wellId, t0: data.t0, t1: data.t1, ai: true,
            params: { mode: "window", pre_min: f.pre_min, post_min: f.post_min, tol, event: data.event || null } }} />
        </div>
        <Caveats c={data.caveats} />
        {bo.n > 0 && <div className="kpis" style={{ marginTop: 8 }}>
          <Kpi l={t("MAE ECD ⓥ blackout")} v={n(bo.mae, 3)} s={t("normal (dengan PWD) {p0} · MW saja {p1}", { p0: n(data.metrics.live?.mae, 3), p1: n(data.metrics.mw?.mae, 3) })} color={C.ecd} />
          <Kpi l={t("Bias")} v={n(bo.bias, 3)} s={t("negatif = ECD ⓥ lebih rendah")} />
          <Kpi l={t("P90 |error|")} v={n(bo.p90, 3)} s={t("maks {p0} ppg", { p0: n(bo.max_abs, 2) })} />
          <Kpi l={t("Dalam ±{p0} ppg", { p0: tol })} v={`${n(bo.within_tol_pct, 1)}%`} s={t("cakupan interval {p0}%", { p0: n(bo.coverage_pct, 1) })} />
          {data.peak && <Kpi l={t("Puncak ECD terukur")} v={n(data.peak.measured)} s={t("ECD ⓥ saat itu {p0} · {p1}", { p0: n(data.peak.virtual_at_measured_peak), p1: wib(data.peak.measured_t) })} />}
        </div>}
        {option && <div className="card" style={{ marginTop: 8 }}><EChart option={option} height={620} /></div>}
        <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1.4fr) minmax(0, 1fr)", alignItems: "start", marginTop: 12 }}>
          <div className="grid">
            <div className="card"><h3>{t("Metrik per metode (jendela blackout)")}</h3><MetricsTable m={data.metrics} keys={["bo", "raw", "mw", "live"]} tol={tol} /></div>
            <div className="card"><h3>{t("Error per lama blackout")}</h3>
              <table><thead><tr><th>{t("Sejak awal blackout")}</th><th>n</th><th>MAE</th><th>{t("Bias")}</th><th>P90</th><th>{t("Maks")}</th><th>±{tol}</th><th>{t("MAE model mentah")}</th><th>{t("MAE MW saja")}</th><th>{t("Offset beku (median)")}</th></tr></thead>
                <tbody>{(data.by_elapsed || []).map((r: any) => (
                  <tr key={r.from_min}><td>{binLabel(r.from_min, BIN_NEXT[r.from_min])}</td><td className="mono">{r.n}</td><td className="mono">{n(r.mae, 3)}</td><td className="mono">{n(r.bias, 3)}</td>
                    <td className="mono" style={{ color: r.p90 > tol ? "#B42318" : undefined }}>{n(r.p90, 3)}</td><td className="mono">{n(r.max_abs, 2)}</td><td className="mono">{n(r.within_tol_pct, 1)}%</td>
                    <td className="mono">{n(r.mae_raw, 3)}</td><td className="mono">{n(r.mae_mw, 3)}</td><td className="mono">{n(r.cal_offset_med, 3)}</td></tr>))}</tbody></table>
            </div>
            <div className="card"><h3>{t("Error per state operasi")}</h3>
              <table><thead><tr><th>{t("State")}</th><th>{t("Menit dinilai")}</th><th>n</th><th>MAE</th><th>{t("Bias")}</th><th>P90</th><th>{t("Maks")}</th></tr></thead>
                <tbody>{(data.by_state || []).map((r: any) => <tr key={r.state}><td>{t(r.operasi)}</td><td className="mono">{r.minutes}</td><td className="mono">{r.n}</td><td className="mono">{n(r.mae, 3)}</td><td className="mono">{n(r.bias, 3)}</td><td className="mono">{n(r.p90, 3)}</td><td className="mono">{n(r.max_abs, 2)}</td></tr>)}</tbody></table>
            </div>
          </div>
          <div className="grid">
            <div className="card"><h3>{t("Alert margin: terukur vs ECD ⓥ blackout")}</h3>
              {data.margin ? (<>
                <table><tbody>
                  <tr><td>{t("Margin ke FG minimum (FG − ECD)")}</td><td className="mono">{n(data.margin.min_up_measured)} / {n(data.margin.min_up_virtual)}</td></tr>
                  <tr><td>{t("Margin ke PP minimum (ECD − maks(PP,SFG))")}</td><td className="mono">{n(data.margin.min_low_measured)} / {n(data.margin.min_low_virtual)}</td></tr>
                  <tr><td>{t("Level alert sama")}</td><td className="mono">{n(data.margin.level_agree_pct, 1)}%</td></tr>
                  <tr><td>{t("Alert keduanya / terlewat / palsu (titik)")}</td><td className="mono">{data.margin.alert_both} / <b style={{ color: data.margin.alert_missed ? "#B42318" : undefined }}>{data.margin.alert_missed}</b> / {data.margin.alert_false}</td></tr>
                  <tr><td>{t("Menit ≥ ADVISORY: terukur / ECD ⓥ")}</td><td className="mono">{data.margin.alert_minutes_measured} / {data.margin.alert_minutes_virtual}</td></tr>
                </tbody></table>
                <div className="small muted">{t("Kiri = dengan ECD terukur, kanan = ECD ⓥ blackout. Ambang: advisory {p0}, warning {p1}, critical {p2} ppg.", { p0: data.margin.thresholds.advisory_margin, p1: data.margin.thresholds.warning_margin, p2: data.margin.thresholds.critical_margin })}</div>
              </>) : <div className="small muted">{t("Belum ada PPFG aktif untuk sumur ini: margin ke FG tidak dihitung.")}</div>}
            </div>
            <div className="card"><h3>{t("Deteksi anomali: dengan PWD vs tanpa PWD")}</h3>
              {detCmp.length === 0 ? <div className="small muted">{t("Tidak ada deteksi di jendela ini.")}</div> : (
                <table><thead><tr><th>{t("Indikator")}</th><th>{t("Dengan PWD")}</th><th>{t("Tanpa PWD")}</th></tr></thead>
                  <tbody>{detCmp.map(([k, r]) => <tr key={k}><td><Level v={r.lv} /> {t(r.label)}</td><td className="mono">{r.w}</td><td className="mono">{r.b}</td></tr>)}</tbody></table>)}
              <p className="note">{t("Residual ECD (terukur vs ECD ⓥ) hanya bisa jalan bila ada PWD. Lonjakan ECD ⓥ, SPP, torque, hookload dan loss/influx tetap jalan tanpa PWD.")}</p>
            </div>
          </div>
        </div>
      </>)}
    </>
  );
}

const BIN_NEXT: Record<number, number> = { 0: 15, 15: 30, 30: 60, 60: 120, 120: 240, 240: 360, 360: 720 };

/* ------------------------------- uji massal ------------------------------- */
function Sweep({ wellId, canReport, onOpen }: { wellId: number; canReport: boolean; onOpen: () => void }) {
  const [f, setF] = useState<any>({ t0: "", t1: "", length_h: 6, step_h: 2, tol: 0.2 });
  const [q, setQ] = useState<any | null>({ length_h: 6, step_h: 2, tol: 0.2 });
  const { data, err, loading } = useFetch<any>(() => (q ? api.get(`/wells/${wellId}/blackout/sweep`, q) : null), [q]);
  useEffect(() => { if (data && !f.t0) setF((x: any) => ({ ...x, t0: toLocalInput(data.t0), t1: toLocalInput(data.t1) })); }, [data, f.t0]);
  const tol = data?.tol ?? f.tol;
  const o = data?.overall || {};
  const option = useMemo(() => {
    const rows = data?.by_elapsed || [];
    if (!rows.length) return null;
    const x = rows.map((r: any) => binLabel(r.from_min, r.to_min));
    return {
      animation: false, backgroundColor: "transparent", legend: { top: 0, textStyle: { fontSize: 11 } },
      tooltip: { ...TIP, axisPointer: { type: "shadow" }, valueFormatter: (v: any) => (v == null ? "—" : Number(v).toFixed(3)) },
      grid: { left: 56, right: 24, top: 40, bottom: 40 },
      xAxis: { type: "category", data: x, ...AX, name: t("lama sejak PWD hilang"), nameLocation: "middle", nameGap: 26 },
      yAxis: { type: "value", ...AX, name: t("|error| ppg"), min: 0 },
      series: [
        { type: "bar", name: t("MAE ECD ⓥ blackout"), data: rows.map((r: any) => r.mae), itemStyle: { color: C.ecd } },
        { type: "line", name: t("P90 |error| ECD ⓥ blackout"), data: rows.map((r: any) => r.p90), lineStyle: { color: "#B42318" }, itemStyle: { color: "#B42318" },
          markLine: { symbol: "none", silent: true, lineStyle: { color: "#5B6775", type: "dashed" }, label: { formatter: t("toleransi ±{p0}", { p0: tol }), fontSize: 10 }, data: [{ yAxis: tol }] } },
        { type: "line", name: t("MAE model mentah"), data: rows.map((r: any) => r.mae_raw), lineStyle: { color: "#A88400", type: "dashed" }, itemStyle: { color: "#A88400" } },
        { type: "line", name: t("MAE ECD = MW"), data: rows.map((r: any) => r.mae_mw), lineStyle: { color: C.mw, type: "dotted" }, itemStyle: { color: C.mw } },
      ],
    };
  }, [data, tol]);
  const open = (w: any) => { sessionStorage.setItem("bo_open", JSON.stringify({ start: w.start, end: w.end, tol })); onOpen(); };
  const [sort, setSort] = useState<"start" | "mae" | "max_abs">("start");
  const wins = useMemo(() => (data?.windows || []).slice().sort((a: any, b: any) => sort === "start" ? a.start.localeCompare(b.start) : (b[sort] ?? 0) - (a[sort] ?? 0)), [data, sort]);
  return (
    <>
      <Err e={err} />
      <div className="card" style={{ marginBottom: 12 }}>
        <div className="row">
          <label className="f">{t("Periode dari (WIB)")}<input type="datetime-local" value={f.t0} onChange={(e) => setF({ ...f, t0: e.target.value })} /></label>
          <label className="f">{t("Sampai (WIB)")}<input type="datetime-local" value={f.t1} onChange={(e) => setF({ ...f, t1: e.target.value })} /></label>
          <label className="f">{t("Lama blackout (jam)")}<input type="number" min={0.25} max={48} step={0.25} value={f.length_h} onChange={(e) => setF({ ...f, length_h: Number(e.target.value) })} style={{ width: 80 }} /></label>
          <label className="f">{t("Mulai tiap (jam)")}<input type="number" min={0.25} max={48} step={0.25} value={f.step_h} onChange={(e) => setF({ ...f, step_h: Number(e.target.value) })} style={{ width: 80 }} /></label>
          <label className="f">{t("Toleransi (ppg)")}<input type="number" step={0.05} min={0.05} max={2} value={f.tol} onChange={(e) => setF({ ...f, tol: Number(e.target.value) })} style={{ width: 80 }} /></label>
          <button className="pri" onClick={() => setQ({ ...f, _: Date.now() })}>{t("Jalankan uji massal")}</button>
          {loading && <span className="muted small">{t("menghitung…")}</span>}
        </div>
        <p className="note">{t("Blackout disimulasikan berulang: mulai tiap N jam sepanjang periode, masing-masing selama 'lama blackout'. Error dikumpulkan per lama sejak PWD hilang. Default periode = 7 hari terakhir yang punya ECD terukur. Batas andal = lama blackout terpanjang dengan P90 |error| ≤ toleransi berturut-turut dari awal.")}</p>
      </div>
      {data && (<>
        <div className="row small muted" style={{ marginBottom: 8 }}>
          <span>{wib(data.t0, true)} → {wib(data.t1, true)} · {data.n_windows}/{data.n_starts}{" "}{t("jendela dinilai")}{data.skipped?.tanpa_label ? t(" ({p0} tanpa ECD terukur valid)", { p0: data.skipped.tanpa_label }) : ""}</span>
          <span>· {t("Model")}{" "}{data.model?.name} ({data.model?.status}, {t("sumur ini")}: {data.model?.well_role})</span>
          <span className="sp" /><SaveReport disabled={!canReport || !data.n_windows} body={{ kind: "blackout", well_id: wellId, t0: data.t0, t1: data.t1, ai: true,
            params: { mode: "sweep", length_h: data.length_h, step_h: data.step_h, tol } }} />
        </div>
        <Caveats c={data.caveats} />
        {o.bo?.n > 0 && <div className="kpis" style={{ marginTop: 8 }}>
          <Kpi l={t("Batas andal ECD ⓥ tanpa PWD")} v={data.horizon_min ? binLabel(0, data.horizon_min).replace(/^0–/, "") : t("tidak tercapai")} s={t("P90 |error| ≤ {p0} ppg", { p0: tol })} color={C.ecd} />
          <Kpi l={t("MAE ECD ⓥ blackout")} v={n(o.bo.mae, 3)} s={t("model mentah {p0} · MW saja {p1}", { p0: n(o.raw?.mae, 3), p1: n(o.mw?.mae, 3) })} />
          <Kpi l={t("Bias")} v={n(o.bo.bias, 3)} s={t("P90 {p0} · maks {p1}", { p0: n(o.bo.p90, 3), p1: n(o.bo.max_abs, 2) })} />
          <Kpi l={t("Dalam ±{p0} ppg", { p0: tol })} v={`${n(o.bo.within_tol_pct, 1)}%`} s={t("n = {p0} titik", { p0: o.bo.n })} />
        </div>}
        {option && <div className="card" style={{ marginTop: 8 }}><h3>{t("Error vs lama sejak PWD hilang")}</h3><EChart option={option} height={320} /></div>}
        <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", alignItems: "start", marginTop: 12 }}>
          <div className="grid">
            <div className="card"><h3>{t("Metrik keseluruhan")}</h3><MetricsTable m={o} keys={["bo", "raw", "mw"]} tol={tol} /></div>
            <div className="card"><h3>{t("Per lama blackout")}</h3>
              <table><thead><tr><th>{t("Sejak awal blackout")}</th><th>{t("Jendela")}</th><th>n</th><th>MAE</th><th>{t("Bias")}</th><th>P50</th><th>P90</th><th>P95</th><th>±{tol}</th></tr></thead>
                <tbody>{(data.by_elapsed || []).map((r: any) => <tr key={r.from_min}><td>{binLabel(r.from_min, r.to_min)}</td><td className="mono">{r.n_windows}</td><td className="mono">{r.n}</td><td className="mono">{n(r.mae, 3)}</td><td className="mono">{n(r.bias, 3)}</td><td className="mono">{n(r.p50, 3)}</td>
                  <td className="mono" style={{ color: r.p90 > tol ? "#B42318" : undefined }}>{n(r.p90, 3)}</td><td className="mono">{n(r.p95, 3)}</td><td className="mono">{n(r.within_tol_pct, 1)}%</td></tr>)}</tbody></table>
            </div>
          </div>
          <div className="card"><div className="row"><h3 style={{ margin: 0 }}>{t("Jendela uji ({p0})", { p0: wins.length })}</h3><span className="sp" />
            <span className="small muted">{t("Urut:")}</span>{(["start", "mae", "max_abs"] as const).map((k) => <button key={k} className={sort === k ? "pri" : ""} style={{ padding: "1px 8px" }} onClick={() => setSort(k)}>{k === "start" ? t("waktu") : k === "mae" ? "MAE" : t("maks")}</button>)}</div>
            <div style={{ maxHeight: 520, overflow: "auto", marginTop: 6 }}>
              <table><thead><tr><th>{t("Mulai (WIB)")}</th><th>{t("MD ft")}</th><th>{t("Lubang")}</th><th>n</th><th>MAE</th><th>{t("Bias")}</th><th>P90</th><th>{t("Maks")}</th><th></th></tr></thead>
                <tbody>{wins.map((w: any) => <tr key={w.start}><td className="mono">{wib(w.start, true)}</td><td className="mono">{ft(w.md)}</td><td className="mono">{w.hole_size ?? "—"}</td><td className="mono">{w.n}</td><td className="mono">{n(w.mae, 3)}</td><td className="mono">{n(w.bias, 3)}</td>
                  <td className="mono" style={{ color: w.p90 > tol ? "#B42318" : undefined }}>{n(w.p90, 3)}</td><td className="mono">{n(w.max_abs, 2)}</td><td><button style={{ padding: "1px 8px" }} onClick={() => open(w)}>{t("Buka")}</button></td></tr>)}</tbody></table>
            </div>
            <div className="small muted">{t("Klik Buka untuk melihat grafik jendela itu di tab Satu jendela.")}</div>
          </div>
        </div>
      </>)}
    </>
  );
}
