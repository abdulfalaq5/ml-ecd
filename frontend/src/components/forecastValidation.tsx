/** Klien 19 Des: validasi forecast lookback — horizon andal maksimum ECD ⓥ per horizon (30 mnt, 1, 2, 4 jam). */
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { n, wib } from "../lib/fmt";
import { t } from "../lib/i18n";
import { AX, EChart, Err, TIP } from "./ui";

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
  useEffect(() => { setOne(null); }, [wellId]);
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
                  <tr key={x.id}><td>{wib(x.t_cut, true)}</td><td>{x.retro ? t("uji coba") : t("real-time")}</td><td>{n(x.horizon_h, 1)}</td><td>{x.created_by}</td>
                    <td>{n(x.mae, 3)}</td><td>{n(x.mae_persist, 3)}</td><td>{x.covered_min != null ? `${x.covered_min} ${t("mnt")}${x.complete ? "" : " …"}` : t("menunggu PWD")}</td></tr>))}</tbody></table>
            </div>)}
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
