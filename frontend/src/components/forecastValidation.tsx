/** Klien 19 Des: validasi forecast lookback — horizon andal maksimum ECD ⓥ per horizon (30 mnt, 1, 2, 4 jam). */
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { n, wib } from "../lib/fmt";
import { t } from "../lib/i18n";
import { AX, EChart, Err, TIP } from "./ui";
import { useApp } from "../lib/ctx";
import { reportPng, RAX, RF, type Tone } from "./reportPng";

const SC: Record<string, { label: string; color: string }> = {
  model: { label: "Model murni (parameter aktual)", color: "#1565C0" },
  actual: { label: "Rencana per jam (dari data aktual)", color: "#E8710A" },
  hold: { label: "Parameter ditahan (tanpa rencana)", color: "#2E7D32" },
};
const pct = (v: any) => (v == null ? "—" : `${Math.round(v * 100)}%`);
const hz = (m: number) => (m <= 0 ? t("tidak ada") : m < 60 ? `${m} ${t("mnt")}` : `${m / 60} ${t("jam")}`);

const TOLS = ["0.05", "0.1", "0.2"];
const multi = (w: any) => (w ? TOLS.map((k) => (w[k] == null ? "—" : Math.round(w[k] * 100))).join(" / ") + "%" : "—");

function Table({ sc, tol, target }: { sc: Record<string, any>; tol: number; target: number }) {
  const keys = Object.keys(SC).filter((k) => sc[k]);
  const bins = sc[keys[0]]?.rows || [];
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="small">
        <thead>
          <tr><th>{t("Horizon")}</th><th>{t("Skenario")}</th><th>{t("Titik")}</th><th>{t("Jam potong")}</th><th>MAE</th><th>RMSE</th><th>Bias</th><th>R²</th>
            <th>{t("Dalam ±{p0} ppg", { p0: tol })}</th><th title={t("Persen titik dalam ±0,05 / ±0,1 / ±0,2 ppg")}>±0,05 / ±0,1 / ±0,2</th>
            <th>{t("MAE ECD tetap")}</th><th>{t("±{p0} ECD tetap", { p0: tol })}</th><th>{t("ECD tetap ±0,05 / ±0,1 / ±0,2")}</th></tr>
        </thead>
        <tbody>
          {bins.map((b: any, i: number) => keys.map((k, j) => {
            const r = sc[k].rows[i];
            const beat = r.mae != null && r.mae < r.mae_persist;
            return (
              <tr key={`${i}-${k}`} style={j === 0 ? { borderTop: "2px solid #D5DCE4" } : undefined}>
                {j === 0 && <td rowSpan={keys.length}><b>{t(b.bin)}</b></td>}
                <td style={{ color: SC[k].color }}>{t(SC[k].label)}</td>
                <td>{r.n}</td><td>{r.n_cut}</td>
                <td style={{ fontWeight: beat ? 700 : 400 }}>{n(r.mae, 3)}</td><td>{n(r.rmse, 3)}</td><td>{n(r.bias, 3)}</td><td>{n(r.r2, 2)}</td>
                <td style={{ color: r.within != null && r.within >= target ? "#2E7D32" : "#D63A40", fontWeight: 700 }}>{pct(r.within)}</td>
                <td className="muted" style={{ whiteSpace: "nowrap" }}>{multi(r.within_t)}</td>
                {j === 0 && <td rowSpan={keys.length}>{n(r.mae_persist, 3)}</td>}
                {j === 0 && <td rowSpan={keys.length}>{pct(r.within_persist)}</td>}
                {j === 0 && <td rowSpan={keys.length} className="muted" style={{ whiteSpace: "nowrap" }}>{multi(r.within_t_persist)}</td>}
              </tr>
            );
          }))}
        </tbody>
      </table>
    </div>
  );
}

function Chart({ sc, target, tol }: { sc: Record<string, any>; target: number; tol: number }) {
  const keys = Object.keys(SC).filter((k) => sc[k]);
  const bins = (sc[keys[0]]?.rows || []).map((r: any) => t(r.bin));
  const series: any[] = keys.map((k) => ({ name: t(SC[k].label), type: "line", data: sc[k].rows.map((r: any) => (r.within == null ? null : Math.round(r.within * 1000) / 10)),
    lineStyle: { color: SC[k].color, width: 2 }, itemStyle: { color: SC[k].color }, symbolSize: 7 }));
  series.push({ name: t("ECD tetap (PWD terakhir)"), type: "line", data: sc[keys[0]].rows.map((r: any) => (r.within_persist == null ? null : Math.round(r.within_persist * 1000) / 10)),
    lineStyle: { color: "#5B6775", type: "dashed", width: 1.5 }, itemStyle: { color: "#5B6775" },
    markLine: { symbol: "none", silent: true, data: [{ yAxis: target * 100, lineStyle: { color: "#D63A40", type: "dashed" }, label: { formatter: t("target {p0}%", { p0: Math.round(target * 100) }), fontSize: 10 } }] } });
  return <EChart height={240} option={{ animation: false, legend: { top: 0, textStyle: { fontSize: 10 } }, tooltip: { ...TIP, trigger: "axis", valueFormatter: (v: any) => (v == null ? "—" : `${v}%`) },
    grid: { left: 50, right: 70, top: 40, bottom: 30 }, xAxis: { type: "category", data: bins, ...AX },
    yAxis: { type: "value", min: (v: any) => Math.max(0, Math.floor(v.min / 10) * 10 - 10), max: 100, name: t("% dalam ±{p0} ppg", { p0: tol }), nameLocation: "middle", nameGap: 36, ...AX }, series }} />;
}

function Reliable({ sc }: { sc: Record<string, any> }) {
  return (
    <div className="small" style={{ margin: "6px 0" }}>
      {Object.keys(SC).filter((k) => sc[k]).map((k) => (
        <div key={k}><span style={{ color: SC[k].color, fontWeight: 700 }}>{t(SC[k].label)}</span>: {t("horizon andal maksimum")} <b>{hz(sc[k].reliable_min)}</b>
          {" · "}{t("lebih baik dari ECD tetap sampai")} <b>{hz(sc[k].beat_min ?? 0)}</b></div>
      ))}
    </div>
  );
}

export function ForecastValidation({ wellId }: { wellId: number | null }) {
  const [step, setStep] = useState(1);
  // klien 19 Des: toleransi & target bisa diubah (ditetapkan Engineering/RTO PHR); dihitung ulang dari pasangan error tersimpan
  const [tol, setTol] = useState(() => +(localStorage.getItem("ecd_fv_tol") || 0.2));
  const [target, setTarget] = useState(() => +(localStorage.getItem("ecd_fv_target") || 0.8));
  const qs = `tol=${tol}&target=${target}`;
  const [one, setOne] = useState<any>(null);
  const [all, setAll] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const timer = useRef<any>(null);
  const [snap, setSnap] = useState<number | null>(null);
  useEffect(() => { setOne(null); setSnap(null); }, [wellId]);
  useEffect(() => () => clearTimeout(timer.current), []);

  const runOne = async () => {
    if (!wellId) return;
    setBusy(true); setErr(null);
    try { setOne(await api.get(`/wells/${wellId}/forecast/validation?step_h=${step}&horizon_h=4&${qs}`)); } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };
  const poll = async (start = false) => {
    try {
      const j = await api.get(`/wells/forecast/validation/all?step_h=2&horizon_h=4&${qs}${start ? "&start=1" : ""}`);
      setAll(j);
      if (j.state === "running") timer.current = setTimeout(() => poll(false), 4000);
    } catch (e: any) { setErr(e.message); }
  };
  useEffect(() => {        // ganti toleransi / target: hitung ulang tampilan (tanpa uji ulang)
    localStorage.setItem("ecd_fv_tol", String(tol)); localStorage.setItem("ecd_fv_target", String(target));
    clearTimeout(timer.current); poll(false); if (one) runOne();
  }, [tol, target]);   // eslint-disable-line react-hooks/exhaustive-deps

  const R = one?.rolling, S = one?.snapshots, A = all?.result;
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <h3>{t("Validasi forecast (lookback)")}</h3>
      <div className="small muted" style={{ marginBottom: 8 }}>
        {t("Di setiap jam potong (pompa hidup, PWD valid) data sesudahnya disembunyikan, ECD diramal 4 jam, lalu dibandingkan dengan PWD aktual per horizon. Tiga skenario: model murni (ECD ⓥ dari parameter aktual per 30 dtk, kalibrasi PWD dibekukan di jam potong), rencana per jam dari data aktual (mesin forecast), dan parameter ditahan (forecast tanpa rencana). Pembanding: ECD tetap = PWD terakhir dibiarkan. Horizon andal = horizon terpanjang berurutan dengan ≥ target titik dalam ±toleransi (bawaan 80% dan ±0,2 ppg; ditetapkan Engineering/RTO PHR, bisa diubah di atas; tabel selalu menampilkan ±0,05 / ±0,1 / ±0,2); 'lebih baik dari ECD tetap' = juga MAE lebih kecil dari ECD tetap (di sumur dengan ECD sangat stabil, ECD tetap hampir sempurna). PWD beku, di luar 7–20 ppg, dan pompa mati (sambung pipa) tidak dinilai; ramalan dibandingkan pada jam bacaan PWD (model dilatih dari bacaan sensor PWD, offset di belakang bit).")}
      </div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <label className="small">{t("Jam potong tiap")}{" "}
          <select value={step} onChange={(e) => setStep(+e.target.value)}>{[0.5, 1, 2, 4].map((v) => <option key={v} value={v}>{v} {t("jam")}</option>)}</select></label>
        <label className="small">{t("Toleransi")}{" "}
          <select value={tol} onChange={(e) => setTol(+e.target.value)}>{[0.05, 0.1, 0.15, 0.2, 0.25, 0.3].map((v) => <option key={v} value={v}>±{v} ppg</option>)}</select></label>
        <label className="small">{t("Target")}{" "}
          <select value={target} onChange={(e) => setTarget(+e.target.value)}>{[0.7, 0.75, 0.8, 0.85, 0.9, 0.95].map((v) => <option key={v} value={v}>≥ {Math.round(v * 100)}%</option>)}</select></label>
        <button className="pri" disabled={busy || !wellId} onClick={runOne}>{busy ? t("Menghitung…") : t("Hitung sumur ini")}</button>
        <button disabled={all?.state === "running"} onClick={() => poll(true)}>
          {all?.state === "running" ? t("Semua sumur: {p0}/{p1} ({p2})", { p0: all.done, p1: all.total || "…", p2: all.current || "" }) : t("Hitung semua sumur (±7 mnt)")}</button>
      </div>
      <Err e={err} />

      {one && (
        <div style={{ marginTop: 10 }}>
          <h4 style={{ margin: "8px 0 4px" }}>{one.well}{" "}<span className="muted small">· {one.model?.name}{one.in_training ? t(" · sumur ini ikut data latih model (hasil model murni terlalu optimis)") : ""}</span></h4>
          {!R || !R.n_cuts ? <div className="small muted">{t("Tidak ada jam potong yang memenuhi (butuh PWD valid sebelum dan sesudah jam potong).")}</div> : (
            <>
              <div className="small muted">{t("{p0} jam potong ({p1} dilewati), data {p2} → {p3}", { p0: R.n_cuts, p1: R.skipped, p2: wib(R.data?.start, true), p3: wib(R.data?.end, true) })}</div>
              <Reliable sc={R.scenarios} />
              <Chart sc={R.scenarios} target={one.target} tol={one.tol} />
              <Table sc={R.scenarios} tol={one.tol} target={one.target} />
            </>
          )}
          <h4 style={{ margin: "12px 0 4px" }}>{t("Snapshot forecast yang dijalankan")}</h4>
          <div className="small muted">{t("Setiap forecast yang dijalankan di halaman ini disimpan dan dinilai otomatis begitu PWD aktual tersedia. Real-time = jam mulai di akhir data; uji coba = jam mulai di masa lalu.")}{" "}
            {t("{p0} snapshot, {p1} real-time, {p2} sudah dinilai.", { p0: S?.n ?? 0, p1: S?.n_live ?? 0, p2: S?.n_scored ?? 0 })}</div>
          {S && ["live", "retro"].map((k) => S[k]?.rows?.some((r: any) => r.n) ? (
            <div key={k} style={{ marginTop: 6 }}>
              <b className="small">{k === "live" ? t("Real-time") : t("Uji coba")}</b>{" "}<span className="small">{t("· horizon andal")} <b>{hz(S[k].reliable_min)}</b></span>
              <Table sc={{ actual: S[k] }} tol={one.tol} target={one.target} />
            </div>) : null)}
          {S?.list?.length > 0 && (
            <div style={{ overflowX: "auto", maxHeight: 220, marginTop: 6 }}>
              <table className="small"><thead><tr><th>{t("Jam mulai")}</th><th>{t("Jenis")}</th><th>{t("Jam")}</th><th>{t("Oleh")}</th><th>MAE</th><th>{t("MAE ECD tetap")}</th><th>{t("Terisi")}</th></tr></thead>
                <tbody>{S.list.map((x: any) => (
                  <tr key={x.id} className="click" title={t("Klik: grafik forecast ini vs PWD aktual")} onClick={() => setSnap(x.id)}
                    style={snap === x.id ? { background: "var(--hover)", fontWeight: 600 } : undefined}><td>{wib(x.t_cut, true)}</td><td>{x.retro ? t("uji coba") : t("real-time")}</td><td>{n(x.horizon_h, 1)}</td><td>{x.created_by}</td>
                    <td>{n(x.mae, 3)}</td><td>{n(x.mae_persist, 3)}</td><td>{x.covered_min != null ? `${x.covered_min} ${t("mnt")}${x.complete ? "" : " …"}` : t("menunggu PWD")}</td></tr>))}</tbody></table>
            </div>)}
          {S?.list?.length > 0 && !snap && <div className="small muted" style={{ marginTop: 4 }}>{t("Klik satu baris snapshot untuk melihat grafik forecast vs PWD aktual (bisa diunduh PNG untuk laporan).")}</div>}
          {snap && wellId && <SnapshotChart wellId={wellId} id={snap} tol={tol} />}
        </div>
      )}

      {A && (
        <div style={{ marginTop: 14 }}>
          <h4 style={{ margin: "8px 0 4px" }}>{t("Semua sumur ber-PWD")}{" "}<span className="muted small">· {A.model?.name} · {t("jam potong tiap {p0} jam", { p0: A.step_h })} · {wib(A.finished, true)}</span></h4>
          <div className="small"><b>{t("Sumur yang tidak ikut data latih model")}</b> ({A.wells.filter((w: any) => !w.in_training).length})</div>
          <Reliable sc={A.combined_unseen} />
          <Chart sc={A.combined_unseen} target={A.target} tol={A.tol} />
          <Table sc={A.combined_unseen} tol={A.tol} target={A.target} />
          <details style={{ marginTop: 8 }}><summary className="small">{t("Gabungan termasuk sumur data latih ({p0})", { p0: (A.train_wells || []).join(", ") })}</summary>
            <Reliable sc={A.combined} /><Table sc={A.combined} tol={A.tol} target={A.target} /></details>
          <details style={{ marginTop: 8 }} open><summary className="small">{t("Per sumur: horizon andal / lebih baik dari ECD tetap, dan % dalam ±{p0} ppg (model murni)", { p0: A.tol })}</summary>
            <div style={{ overflowX: "auto" }}>
              <table className="small"><thead><tr><th>{t("Sumur")}</th><th>{t("Jam potong")}</th>{Object.keys(SC).map((k) => <th key={k} style={{ color: SC[k].color }}>{t(SC[k].label)}</th>)}
                {(A.wells[0]?.model_rows || []).map((r: any) => <th key={r.bin}>{t(r.bin)}</th>)}</tr></thead>
                <tbody>{A.wells.map((w: any) => (
                  <tr key={w.well_id}><td>{w.well}{w.in_training ? " ●" : ""}</td><td>{w.n_cuts}</td>
                    {Object.keys(SC).map((k) => <td key={k}>{hz(w[`${k}_reliable_min`])}<span className="muted"> / {hz(w[`${k}_beat_min`] ?? 0)}</span></td>)}
                    {w.model_rows.map((r: any) => <td key={r.bin} style={{ color: r.within != null && r.within >= A.target ? "#2E7D32" : "#D63A40" }}>{pct(r.within)}</td>)}</tr>))}</tbody></table>
              <div className="small muted">{t("● = ikut data latih model (hasil model murni terlalu optimis).")}</div>
            </div>
          </details>
        </div>
      )}
      {all?.state === "error" && <Err e={all.error} />}
    </div>
  );
}

/** Klien 20 Des: laporan tiap 2 jam — forecast yang dijalankan sebelumnya vs PWD aktual sesudahnya, plus tabel per jam (ikut PNG). */
function SnapshotChart({ wellId, id, tol }: { wellId: number; id: number; tol: number }) {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let live = true; setD(null); setErr(null);
    api.get(`/wells/${wellId}/forecast/snapshots/${id}?tol=${tol}`).then((r) => live && setD(r)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [wellId, id, tol]);
  const { well } = useApp();
  if (err) return <Err e={err} />;
  if (!d) return <div className="small muted" style={{ marginTop: 8 }}>{t("Memuat snapshot…")}</div>;
  const S = d.summary, pairs = (o: any) => o.t.map((x: string, i: number) => [x, o.ecd[i]]);
  const title = t("Forecast {p0} vs PWD aktual · {p1}", { p0: wib(d.t_cut, true), p1: d.well });
  const sub = S ? t("Terisi {p0} mnt · MAE {p1} ppg · bias {p2} ppg · {p3} dalam ±{p4} ppg · MAE ECD tetap {p5} ppg", {
    p0: S.covered_min, p1: n(S.mae, 3), p2: (S.bias > 0 ? "+" : "") + n(S.bias, 3), p3: pct(S.within), p4: d.tol, p5: n(S.mae_persist, 3) })
    + (S.in_band != null ? " · " + t("{p0} dalam pita P10–P90", { p0: pct(S.in_band) }) : "")
    : t("Belum ada PWD aktual sesudah jam mulai (data terakhir {p0}).", { p0: wib(d.data_end, true) });
  const all = [...d.forecast.ecd, ...d.actual.ecd, ...(d.forecast.p10 || []), ...(d.forecast.p90 || [])].filter((v: any) => v != null) as number[];
  const lo = all.length ? Math.floor((Math.min(...all) - 0.2) * 10) / 10 : undefined, hi = all.length ? Math.ceil((Math.max(...all) + 0.2) * 10) / 10 : undefined;
  const series: any[] = [
    { name: t("PWD aktual"), type: "line", data: pairs(d.actual), showSymbol: false, connectNulls: false, lineStyle: { width: 1.4, color: "#1B2430" }, itemStyle: { color: "#1B2430" }, z: 3 },
    { name: t("Forecast {p0}", { p0: wib(d.t_cut) }), type: "line", data: pairs(d.forecast), showSymbol: false, connectNulls: false, lineStyle: { width: 2.4, color: "#E8710A" }, itemStyle: { color: "#E8710A" }, z: 4,
      markLine: { symbol: "none", silent: true, data: [{ xAxis: d.t_cut, lineStyle: { color: "#1B2430", type: "solid" }, label: { formatter: t("jam mulai"), position: "insideEndTop", fontSize: 10 } },
        ...(d.data_end ? [{ xAxis: d.data_end, lineStyle: { color: "#9AA5B1", type: "dashed" }, label: { formatter: t("data terakhir"), position: "insideEndTop", fontSize: 10 } }] : [])] } },
    // pita toleransi di sekitar ramalan
    { name: t("±{p0} ppg", { p0: d.tol }), type: "line", data: d.forecast.t.map((x: string, i: number) => [x, d.forecast.ecd[i] == null ? null : d.forecast.ecd[i] - d.tol]),
      showSymbol: false, lineStyle: { opacity: 0 }, stack: "tol", silent: true, itemStyle: { color: "#E8710A" } },
    { name: t("±{p0} ppg", { p0: d.tol }), type: "line", data: d.forecast.t.map((x: string, i: number) => [x, d.forecast.ecd[i] == null ? null : 2 * d.tol]),
      showSymbol: false, lineStyle: { opacity: 0 }, stack: "tol", silent: true, areaStyle: { color: "#E8710A", opacity: 0.15 }, itemStyle: { color: "#E8710A" } },
  ];
  if (d.last != null) series.push({ name: t("ECD tetap (PWD terakhir)"), type: "line", data: [[d.t_cut, d.last], [d.forecast.t[d.forecast.t.length - 1] || d.t_cut, d.last]],
    showSymbol: false, lineStyle: { width: 1.2, type: "dashed", color: "#5B7A99" }, itemStyle: { color: "#5B7A99" } });
  series.push(...bandSeries(d, 1.3, 7));
  const head = [t("Jam ke"), t("Jam (WIB)"), t("Titik"), t("PWD aktual"), t("Forecast"), t("Selisih"), "MAE", t("Dalam ±{p0}", { p0: d.tol }), t("MAE ECD tetap")];
  const t0 = new Date(d.t_cut).getTime();
  const rows = d.hourly.map((h: any) => [h.h, `${wib(new Date(t0 + (h.h - 1) * 3600e3).toISOString())}–${wib(new Date(t0 + h.h * 3600e3).toISOString())}`, h.n,
    n(h.y, 2), n(h.p, 2), (h.diff > 0 ? "+" : "") + n(h.diff, 2), n(h.mae, 3), pct(h.within), n(h.mae_persist, 3)]);
  const report = () => reportPng({ ...snapReport(d, well), file: `${d.well}_prediksi-vs-aktual_${d.t_cut.slice(0, 13)}` });
  return (
    <div style={{ marginTop: 10 }}>
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 4 }}>
        <button className="pri" disabled={!S} title={t("Gambar 16:9 untuk laporan (WhatsApp / slide)")} onClick={report}>{t("PNG laporan")}</button></div>
      <EChart height={340} png pngTable={rows.length ? { title: t("Per jam sesudah jam mulai (rata-rata, ppg)"), head, rows, hot: (r) => Math.abs(parseFloat(String(r[5]).replace(",", "."))) > d.tol } : undefined}
        option={{
          title: { text: title, subtext: sub, left: 10, top: 4, textStyle: { fontSize: 13, color: "#1B2430" }, subtextStyle: { fontSize: 11, color: "#5B6775" } },
          tooltip: { ...TIP, valueFormatter: (v: any) => (v == null ? "—" : `${n(v, 2)} ppg`) },
          legend: { bottom: 0, textStyle: { fontSize: 11 }, data: [t("PWD aktual"), t("Forecast {p0}", { p0: wib(d.t_cut) }), t("±{p0} ppg", { p0: d.tol }), t("ECD tetap (PWD terakhir)"), ...bandLegend(d)] },
          grid: { left: 56, right: 20, top: 62, bottom: 56 },
          xAxis: { type: "time", ...AX, axisLabel: { ...AX.axisLabel, formatter: (v: number) => wib(new Date(v).toISOString()) } },
          yAxis: { type: "value", min: lo, max: hi, name: "ECD (ppg)", nameLocation: "middle", nameGap: 40, ...AX },
          series }} />
      {rows.length > 0 && (
        <div style={{ overflowX: "auto", marginTop: 6 }}>
          <table className="small"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>{rows.map((r: any[]) => <tr key={r[0]}>{r.map((v, i) => <td key={i} style={i === 5 && Math.abs(parseFloat(String(v).replace(",", "."))) > d.tol ? { color: "#D63A40", fontWeight: 600 } : undefined}>{v}</td>)}</tr>)}</tbody></table>
        </div>)}
      <Anomalies d={d} />
      {d.plan?.length > 0 && <div className="small muted" style={{ marginTop: 4 }}>{t("Rencana snapshot ini:")}{" "}{d.plan.map((p: any) => `${p.op}${p.hours != null ? ` ${n(p.hours, 1)} ${t("jam")}` : ""}${p.flow != null ? ` · ${n(p.flow, 0)} gpm` : ""}${p.rop != null ? ` · ROP ${n(p.rop, 0)}` : ""}${p.mw != null ? ` · MW ${n(p.mw, 1)}` : ""}${p.to_md != null ? ` → ${n(p.to_md, 0)} ft` : ""}`).join(" | ")}{" · "}{d.model}{" · "}{t("oleh")} {d.created_by}</div>}
    </div>
  );
}

/** Klien 24 Des: pita keyakinan P10–P90 empiris di sekitar ramalan snapshot (garis putus-putus ungu) dan PWD di luar pita
 *  (merah = di atas P90, biru = di bawah P10). */
const BAND_C = "#7B4FD6", ABOVE_C = "#D63A40", BELOW_C = "#2F6FD1";
function bandLegend(d: any): string[] {
  if (!d.forecast?.p10) return [];
  const sd = d.outside?.side || [];
  return [t("Pita P10–P90"), ...(sd.includes("above") ? [t("PWD di atas pita")] : []), ...(sd.includes("below") ? [t("PWD di bawah pita")] : [])];
}
function bandSeries(d: any, width: number, size: number): any[] {
  if (!d.forecast?.p10) return [];
  const line = (k: "p10" | "p90") => ({ name: t("Pita P10–P90"), type: "line", data: d.forecast.t.map((x: string, i: number) => [x, d.forecast[k][i]]), showSymbol: false,
    connectNulls: false, silent: true, z: 2, lineStyle: { width, type: [6, 4], color: BAND_C }, itemStyle: { color: BAND_C } });
  const pts = (side: string, name: string, color: string) => {
    const o = d.outside || { t: [], ecd: [], side: [] };
    const data = o.t.map((x: string, i: number) => (o.side[i] === side ? [x, o.ecd[i]] : null)).filter(Boolean);
    return data.length ? [{ name, type: "scatter", data, symbolSize: size, z: 6, itemStyle: { color } }] : [];
  };
  return [line("p10"), line("p90"), ...pts("above", t("PWD di atas pita"), ABOVE_C), ...pts("below", t("PWD di bawah pita"), BELOW_C)];
}
function Anomalies({ d }: { d: any }) {
  const a: any[] = d.anomalies || [];
  if (!d.forecast?.p10) return null;
  return (
    <div className="small" style={{ marginTop: 6 }}>
      {a.length ? <>
        <b>{t("PWD keluar pita P10–P90")}</b>{" "}<span className="muted">{t("(≥ 3 bacaan berurutan; 1–2 bacaan = noise PWD)")}</span>
        <table className="small" style={{ marginTop: 4 }}><thead><tr><th>{t("Jam (WIB)")}</th><th>{t("Arah")}</th><th>{t("Lama")}</th><th>{t("PWD ekstrem")}</th><th>{t("Lewat tepi pita")}</th><th>{t("Kemungkinan")}</th></tr></thead>
          <tbody>{a.map((x: any, i: number) => <tr key={i}>
            <td>{wib(x.t0)}–{wib(x.t1)}</td>
            <td style={{ color: x.side === "above" ? ABOVE_C : BELOW_C, fontWeight: 600 }}>{x.side === "above" ? t("di atas P90") : t("di bawah P10")}</td>
            <td>{n(x.minutes, 0)} {t("mnt")}</td><td>{n(x.y_ext, 2)} ppg</td><td>{n(x.max_dev, 2)} ppg</td>
            <td>{x.max_dev >= 1.5 ? t("lonjakan tidak wajar (≥ 1,5 ppg dari pita): kemungkinan bacaan PWD bermasalah") : x.side === "above" ? t("cutting menumpuk / pack-off, MW naik di luar rencana, atau rencana berubah") : t("pompa / ROP di bawah rencana, MW turun, loss, atau PWD bermasalah")}</td></tr>)}</tbody></table>
      </> : <span className="muted">{t("Tidak ada periode PWD keluar pita P10–P90 (≥ 3 bacaan berurutan).")}</span>}
      <div className="muted" style={{ marginTop: 2 }}>{t("Pita P10–P90 = sebaran selisih PWD − ramalan dari uji mundur {p0} ramalan di {p1} sumur (±{p2}% PWD di dalamnya); melebar dengan jam ke depan.", { p0: d.band?.cuts, p1: d.band?.wells, p2: d.band?.coverage })}</div>
    </div>);
}

/** Klien 20 Des: PNG laporan "prediksi sebelumnya vs PWD aktual" — header, KPI berwarna, jam meleset diarsir, batang selisih per jam. */
function snapReport(d: any, well: any) {
  const S = d.summary, tol = d.tol, t0 = new Date(d.t_cut).getTime();
  const fcName = t("Prediksi {p0}", { p0: wib(d.t_cut) });
  const pairs = (o: any) => o.t.map((x: string, i: number) => [x, o.ecd[i]]);
  const hr = (h: number, k: number) => new Date(t0 + (h - 1 + k) * 3600e3).toISOString();
  const miss = d.hourly.filter((h: any) => Math.abs(h.diff) > tol);
  const all = [...d.forecast.ecd, ...d.actual.ecd, ...(d.forecast.p10 || []), ...(d.forecast.p90 || [])].filter((v: any) => v != null) as number[];
  const lo = Math.floor((Math.min(...all) - tol - 0.1) * 10) / 10, hi = Math.ceil((Math.max(...all) + tol + 0.1) * 10) / 10;
  const xmax = Math.max(new Date(d.forecast.t[d.forecast.t.length - 1] || d.t_cut).getTime(), new Date(d.data_end || d.t_cut).getTime());
  const xa = (gi: number, show: boolean) => ({ type: "time", gridIndex: gi, min: t0 - 3600e3, max: xmax, ...RAX,
    axisLabel: { ...RAX.axisLabel, show, formatter: (v: number) => wib(new Date(v).toISOString()) }, splitLine: { show: true, lineStyle: { color: "#EEF1F5" } } });
  const option = {
    legend: { top: 0, right: 10, itemWidth: 34, itemHeight: 14, textStyle: { fontSize: RF.legend, color: "#1B2430" }, data: [t("PWD aktual"), fcName, t("±{p0} ppg", { p0: tol }), t("ECD tetap (PWD terakhir)"), t("Meleset > ±{p0}", { p0: tol }), ...bandLegend(d)] },
    grid: [{ left: 96, right: 40, top: 56, bottom: "34%" }, { left: 96, right: 40, top: "71%", bottom: 44 }],
    xAxis: [xa(0, false), xa(1, true)],
    yAxis: [{ type: "value", gridIndex: 0, min: lo, max: hi, name: "ECD (ppg)", nameLocation: "middle", nameGap: 70, ...RAX },
      { type: "value", gridIndex: 1, name: t("Selisih"), nameLocation: "middle", nameGap: 70, ...RAX, splitNumber: 2,
        min: Math.floor(Math.min(-tol, ...d.hourly.map((h: any) => h.diff)) * 13.5) / 10, max: Math.ceil(Math.max(tol, ...d.hourly.map((h: any) => h.diff)) * 13.5) / 10,
        axisLabel: { ...RAX.axisLabel, formatter: (v: number) => (v > 0 ? "+" : "") + n(v, 1) } }],
    series: [
      { name: t("Meleset > ±{p0}", { p0: tol }), type: "line", data: [], itemStyle: { color: "#F8C9C9" },
        markArea: { silent: true, itemStyle: { color: "#FDE3E3" }, data: miss.map((h: any) => [{ xAxis: hr(h.h, 0) }, { xAxis: hr(h.h, 1) }]) } },
      { name: t("±{p0} ppg", { p0: tol }), type: "line", data: d.forecast.t.map((x: string, i: number) => [x, d.forecast.ecd[i] == null ? null : d.forecast.ecd[i] - tol]),
        showSymbol: false, lineStyle: { opacity: 0 }, stack: "tol", silent: true, itemStyle: { color: "#F6B26B" } },
      { name: t("±{p0} ppg", { p0: tol }), type: "line", data: d.forecast.t.map((x: string, i: number) => [x, d.forecast.ecd[i] == null ? null : 2 * tol]),
        showSymbol: false, lineStyle: { opacity: 0 }, stack: "tol", silent: true, areaStyle: { color: "#F6B26B", opacity: 0.28 }, itemStyle: { color: "#F6B26B" } },
      ...(d.last != null ? [{ name: t("ECD tetap (PWD terakhir)"), type: "line", data: [[d.t_cut, d.last], [new Date(xmax).toISOString(), d.last]], showSymbol: false,
        lineStyle: { width: 2.5, type: [10, 6], color: "#5B7A99" }, itemStyle: { color: "#5B7A99" } }] : []),
      ...bandSeries(d, 2.5, 10),
      { name: t("PWD aktual"), type: "line", data: pairs(d.actual), showSymbol: false, connectNulls: false, lineStyle: { width: 3.5, color: "#14304F" }, itemStyle: { color: "#14304F" }, z: 4 },
      { name: fcName, type: "line", data: pairs(d.forecast), showSymbol: false, connectNulls: false, lineStyle: { width: 5, color: "#E8710A" }, itemStyle: { color: "#E8710A" }, z: 5,
        markLine: { symbol: "none", silent: true, data: [{ xAxis: d.t_cut, lineStyle: { color: "#14304F", type: "solid", width: 2 },
          label: { formatter: t("mulai prediksi {p0}", { p0: wib(d.t_cut) }), position: "insideEndTop", fontSize: RF.label, fontWeight: 600, color: "#14304F" } }] } },
      // batang per jam digambar sebagai kotak 'custom' (bar di sumbu waktu melebarkan sumbu, jadi tidak sejajar dengan grafik atas)
      { name: "diff", type: "custom", xAxisIndex: 1, yAxisIndex: 1, silent: true,
        data: d.hourly.map((h: any) => [t0 + (h.h - 1) * 3600e3, t0 + h.h * 3600e3, h.diff]),
        renderItem: (_p: any, api: any) => {
          const a = api.coord([api.value(0), 0]), b = api.coord([api.value(1), api.value(2)]), w = b[0] - a[0], v = api.value(2);
          const bad = Math.abs(v) > tol, x = a[0] + w * 0.12, bw = w * 0.76, y = Math.min(a[1], b[1]), hh = Math.max(2, Math.abs(b[1] - a[1]));
          return { type: "group", children: [
            { type: "rect", shape: { x, y, width: bw, height: hh, r: 4 }, style: { fill: bad ? "#D63A40" : "#2E9E5B" } },
            { type: "text", style: { text: (v > 0 ? "+" : "") + n(v, 2), x: x + bw / 2, y: v >= 0 ? y - 6 : y + hh + 6, align: "center",
              verticalAlign: v >= 0 ? "bottom" : "top", fontSize: RF.label, fontWeight: 700, fill: "#1B2430" } }] };
        },
        markLine: { symbol: "none", silent: true, data: [{ yAxis: 0, lineStyle: { color: "#5B6775", type: "solid" }, label: { show: false } },
          { yAxis: tol, lineStyle: { color: "#D63A40", type: "dashed" }, label: { show: false } }, { yAxis: -tol, lineStyle: { color: "#D63A40", type: "dashed" }, label: { show: false } }] } },
    ],
  };
  const tone = (v: number, a: number, b: number, hiGood = false): Tone => (hiGood ? (v >= a ? "good" : v >= b ? "warn" : "bad") : (v <= a ? "good" : v <= b ? "warn" : "bad"));
  const better = S.mae <= S.mae_persist;
  const kpis = [
    { label: t("Selisih rata-rata"), value: `${n(S.mae, 2)} ppg`, sub: t("{p0} mnt PWD aktual · maks {p1}", { p0: S.covered_min, p1: n(S.max_abs, 2) }), tone: tone(S.mae, tol / 2, tol) },
    { label: t("Arah prediksi"), value: Math.abs(S.bias) < 0.02 ? t("pas") : S.bias > 0 ? t("lebih tinggi {p0}", { p0: n(S.bias, 2) }) : t("lebih rendah {p0}", { p0: n(-S.bias, 2) }),
      sub: t("rata-rata prediksi − aktual (ppg)"), tone: tone(Math.abs(S.bias), tol / 2, tol) },
    { label: t("Dalam ±{p0} ppg", { p0: tol }), value: `${Math.round(S.within * 100)}%`, sub: t("{p0} dari {p1} jam tepat", { p0: d.hourly.length - miss.length, p1: d.hourly.length }), tone: tone(S.within, 0.8, 0.5, true) },
    { label: t("Dibanding ECD tetap"), value: better ? t("lebih baik") : t("lebih buruk"), sub: t("ECD tetap meleset {p0} ppg", { p0: n(S.mae_persist, 2) }), tone: (better ? "good" : "warn") as Tone },
  ];
  const wn = well && well.name === d.well && well.rig ? `${well.rig} / ${d.well}` : d.well;
  return { title: t("Prediksi ECD vs PWD aktual"), sub: t("{p0} · prediksi {p1} · PWD sampai {p2}", { p0: wn, p1: wib(d.t_cut, true), p2: wib(d.data_end, true) }), kpis, option,
    foot: (S.in_band != null ? t("{p0} PWD dalam pita P10–P90", { p0: `${Math.round(S.in_band * 100)}%` }) + ((d.anomalies || []).length ? " (" + t("{p0} periode di luar pita", { p0: d.anomalies.length }) + ")" : "") + " · " : "") + t("Model {p0} · rencana: {p1} · oleh {p2}", { p0: d.model || "—", p1: (d.plan || []).map((p: any) => `${p.op}${p.hours != null ? ` ${n(p.hours, 1)} ${t("jam")}` : ""}${p.flow != null ? ` ${n(p.flow, 0)} gpm` : ""}${p.to_md != null ? ` → ${n(p.to_md, 0)} ft` : ""}`).join(", "), p2: d.created_by }) };
}
