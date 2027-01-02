import { useEffect, useMemo, useRef, useState } from "react";
import { EChart, grad, TIP } from "./ui";
import { ft, n, TZ, wib } from "../lib/fmt";
import { lang, t } from "../lib/i18n";
import { useApp } from "../lib/ctx";
import { exportPhrPdf, exportPhrPng } from "./phrExport";

/** Standarisasi Template Log PHR WK Rokan (klien 13 Des 2026): 5 track, waktu ke bawah, 1 inci = 10 menit; urutan, warna,
 *  dan skala mengikuti templatenya. `k` null = kanal di template yang belum disimpan sistem (ditulis abu-abu). ECD ⓥ bukan
 *  bagian template: ikut di skala ECD karena banyak section tanpa PWD. */
export const PHR = "PHR WK Rokan";
export type Cv = { k: string | null; name: string; unit: string; color: string; min: number; max: number; f?: number; d?: number; dash?: boolean };
export const RED = "#E03C31", BLUE = "#2F6FD1", BLACK = "#1B2430", GREEN = "#3E9B35", SKY = "#2FA4DC";
export const TRACKS: Cv[][] = [
  [],
  [{ k: "block_pos", name: "Block Position", unit: "ft", color: RED, min: 0, max: 80, d: 1 },
    { k: "hookload", name: "Hook Load", unit: "klbs", color: BLUE, min: 0, max: 400, d: 1 },
    { k: "wob", name: "WOB", unit: "klbs", color: BLACK, min: 0, max: 50, d: 1 },
    { k: null, name: "Gamma Ray", unit: "API", color: "#7BC96F", min: 0, max: 150 }],
  [{ k: "rpm", name: "Surface RPM", unit: "rpm", color: RED, min: 0, max: 150 },
    { k: "torque", name: "Torque", unit: "ft-lbs", color: GREEN, min: 0, max: 15000, f: 1000 },   // tersimpan dalam kft·lb
    { k: "rop", name: "ROP", unit: "ft/hr", color: SKY, min: 0, max: 500 },
    { k: null, name: "MWD Collar RPM", unit: "rpm", color: BLACK, min: 0, max: 200 },
    { k: null, name: "Stick Slip", unit: "rpm", color: "#C65BC0", min: 0, max: 200 },
    { k: null, name: "Impeller RPM", unit: "rpm", color: "#B8561F", min: 0, max: 200 }],
  [{ k: "spp", name: "Stand Pipe Pressure", unit: "psi", color: RED, min: 0, max: 3000 },
    { k: "flow_in", name: "Flowrate", unit: "gpm", color: BLUE, min: 0, max: 1000 },
    { k: "ecd", name: "ECD", unit: "ppg", color: GREEN, min: 8.5, max: 13, d: 2 },
    { k: "ecd_pred", name: "ECD ⓥ", unit: "ppg", color: GREEN, min: 8.5, max: 13, d: 2, dash: true },
    { k: "anp", name: "Annular Pressure", unit: "psi", color: BLACK, min: 0, max: 3000 }],
  [{ k: null, name: "Bottom Hole Temperature", unit: "°F", color: RED, min: 0, max: 312 }],
];
// klien 1 Jan: skala bisa diatur manual per kurva (disimpan di browser); kosong = standar template PHR
export type Scale = Record<string, [number, number]>;
const SCALE_KEY = "phr_scale_v1";
export const loadScale = (): Scale => { try { return JSON.parse(localStorage.getItem(SCALE_KEY) || "{}") || {}; } catch { return {}; } };
const saveScale = (x: Scale) => { try { localStorage.setItem(SCALE_KEY, JSON.stringify(x)); } catch { /* storage penuh / diblokir */ } };
export const withScale = (sc: Scale): Cv[][] => TRACKS.map((tr) => tr.map((c) => {
  const k = c.k === "ecd_pred" ? "ecd" : c.k;      // ECD ⓥ selalu satu skala dengan ECD
  return k && sc[k] ? { ...c, min: sc[k][0], max: sc[k][1] } : c;
}));

// latar gradasi tiap track (klien 14 Des); urutan track, warna kurva, dan skala tetap mengikuti standar
export const TINT = ["#5B6775", BLUE, GREEN, "#E07A10", SKY];
export const ROMAN = ["I", "II", "III", "IV", "V"], W = [12, 22, 22, 22, 22], LEFT = W.map((_, i) => W.slice(0, i).reduce((a, b) => a + b, 0));
const MIN10 = 600_000, PX10 = 96, MAX_PX = 12_000, GAP = 300_000, PAD = 10;

export function PhrLog({ s, events, hidden, toggle, viewKey, atEnd }: { s: Record<string, any[]>; events: any[]; hidden: Record<string, boolean>;
  toggle: (k: string) => void; viewKey: string; atEnd: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const { well } = useApp();
  const [scale, setScaleState] = useState<Scale>(loadScale);
  const setScale = (x: Scale) => { setScaleState(x); saveScale(x); };
  const [editScale, setEditScale] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const tracks = useMemo(() => withScale(scale), [scale]);
  const manual = Object.keys(scale).length > 0;
  const ms = useMemo(() => (s.t || []).map((x: string) => +new Date(x)), [s]);
  const y0 = Math.floor((ms[0] ?? 0) / MIN10) * MIN10, y1 = Math.max(y0 + MIN10, Math.ceil((ms[ms.length - 1] ?? 0) / MIN10) * MIN10);
  const full = (y1 - y0) / MIN10 * PX10, height = Math.min(full, MAX_PX) + PAD * 2;
  // rentang panjang: label tiap 30 mnt / 1 jam / … supaya tidak bertumpuk
  const step = MIN10 * ([1, 3, 6, 18, 36, 144].find((k) => (height / ((y1 - y0) / MIN10)) * k >= 40) ?? 432);
  const has = useMemo(() => Object.fromEntries(tracks.flat().filter((c) => c.k).map((c) => [c.k!, (s[c.k!] || []).some((v) => v != null)])), [s]);

  const option = useMemo(() => phrOption({ s, ms, has, hidden, events, y0, y1, step, height, tracks }), [s, ms, has, hidden, events, y0, y1, step, height, tracks]);
  const wellName = well ? (well.rig ? `${well.rig} / ${well.name}` : well.name) : undefined;
  const run = async (kind: "png" | "pdf") => {
    setBusy(kind); setErr(null);
    try {
      const arg = { s, ms, has, hidden, events, tracks, y0, y1, well: wellName, manual };
      if (kind === "png") await exportPhrPng(arg); else await exportPhrPdf(arg);
    } catch (e: any) { setErr(e?.message || String(e)); } finally { setBusy(null); }
  };
  const setOne = (k: string, i: 0 | 1, v: string) => {
    const std = TRACKS.flat().find((c) => c.k === k)!, cur = scale[k] ?? [std.min, std.max];
    const x = Number(v); if (v === "" || !Number.isFinite(x)) return;
    const nx: [number, number] = i === 0 ? [x, cur[1]] : [cur[0], x];
    const next = { ...scale };
    if (nx[0] === std.min && nx[1] === std.max) delete next[k]; else next[k] = nx;
    setScale(next);
  };

  // realtime: buka di data terbaru (bawah); rentang pilihan: dari awal
  useEffect(() => { if (box.current) box.current.scrollTop = atEnd ? box.current.scrollHeight : 0; }, [viewKey, atEnd]);

  return (
    <>
      <div className="row small" style={{ marginBottom: 6, gap: 6 }}>
        <button onClick={() => setEditScale(!editScale)}>{t("Skala")}{manual ? " *" : ""}</button>
        {manual && <span className="muted">{t("skala manual (bukan standar PHR)")}</span>}
        <span className="sp" />
        <button disabled={!!busy || !ms.length} onClick={() => run("png")} title={t("Seluruh rentang yang tampil sebagai satu gambar")}>{busy === "png" ? "…" : "PNG"}</button>
        <button disabled={!!busy || !ms.length} onClick={() => run("pdf")} title={t("A4, 1 inci = 10 menit (60 menit per halaman)")}>{busy === "pdf" ? "…" : "PDF"}</button>
        {err && <span className="small" style={{ color: "#B42318" }}>{err}</span>}
      </div>
      {editScale && (
        <div className="card" style={{ marginBottom: 8, padding: 8 }}>
          <div className="row small" style={{ marginBottom: 6 }}><b>{t("Skala per kurva (min – max)")}</b><span className="sp" />
            <button disabled={!manual} onClick={() => setScale({})}>{t("Kembali ke standar PHR")}</button></div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: "4px 14px" }}>
            {TRACKS.flat().filter((c) => c.k && c.k !== "ecd_pred" && has[c.k]).map((c) => {
              const cur = scale[c.k!] ?? [c.min, c.max];
              return (
                <label key={c.k} className="row small" style={{ gap: 4 }} title={t("Standar PHR: {p0} – {p1}", { p0: c.min, p1: c.max })}>
                  <span style={{ color: c.color, fontWeight: 600, flex: 1, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{c.name} <span className="dim">{c.unit}</span>{scale[c.k!] ? " *" : ""}</span>
                  <input type="number" key={`${c.k}-0-${cur[0]}`} defaultValue={cur[0]} style={{ width: 64 }} onBlur={(e) => setOne(c.k!, 0, e.target.value)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />
                  <span>–</span>
                  <input type="number" key={`${c.k}-1-${cur[1]}`} defaultValue={cur[1]} style={{ width: 64 }} onBlur={(e) => setOne(c.k!, 1, e.target.value)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />
                </label>);
            })}
          </div>
          <p className="note" style={{ margin: "6px 0 0" }}>{t("Disimpan di browser ini. ECD dan ECD ⓥ berbagi skala. PNG / PDF ikut skala ini.")}</p>
        </div>
      )}
      <div ref={box} style={{ maxHeight: 780, overflowY: "auto", border: "1px solid #9AA5B1" }}>
        <div style={{ position: "sticky", top: 0, zIndex: 2, background: "#fff", display: "grid", gridTemplateColumns: W.map((w) => `${w}%`).join(" "), borderBottom: "1px solid #1B2430" }}>
          {tracks.map((tr, i) => (
            <div key={i} style={{ background: `linear-gradient(90deg, ${TINT[i]}26, ${TINT[i]}08)`, borderRight: i < 4 ? "1px solid #9AA5B1" : undefined, fontSize: 11, textAlign: "center", minWidth: 0 }}>
              <div style={{ fontWeight: 700, color: "#FFFFFF", background: "linear-gradient(90deg, #14304F, #2F6FD1)", padding: "4px 0" }}>TRACK {ROMAN[i]}</div>
              {i === 0 && <div style={{ padding: "3px 2px" }}><div style={{ color: RED, fontWeight: 600 }}>Time and Date</div><div>{full > MAX_PX ? t("skala dirapatkan") : "1 inch : 10 min"}</div><div style={{ marginTop: 8, fontWeight: 600 }}>Bit Depth (ft)</div></div>}
              {tr.map((c) => {
                const off = !c.k || !has[c.k];
                return (
                  <div key={c.name} role={off ? undefined : "button"} title={off ? t("Kanal ini belum ada datanya di sistem untuk rentang ini") : t("Klik untuk menyembunyikan / menampilkan")} onClick={() => !off && toggle(c.k!)}
                    style={{ padding: "2px 5px", borderBottom: "1px solid #E3E8EE", color: off ? "#9AA5B1" : c.color, opacity: !off && hidden[c.k!] ? 0.35 : 1, cursor: off ? "default" : "pointer" }}>
                    <div style={{ fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{c.name} <span style={{ fontWeight: 400 }}>{off ? t("(belum ada data)") : c.unit}</span></div>
                    <div className="mono" style={{ display: "flex", alignItems: "center", gap: 4, fontWeight: c.k && scale[c.k] ? 700 : undefined }}><span>{c.min}</span><i style={{ flex: 1, borderTop: `${c.k === "ecd" ? 2 : 1.5}px ${c.dash ? "dashed" : "solid"} ${off ? "#D5DCE4" : c.color}` }} /><span>{c.max}</span></div>
                  </div>);
              })}
              {i === 4 && <div style={{ color: SKY, fontWeight: 600, padding: "3px 0" }}>Remark Operation</div>}
            </div>
          ))}
        </div>
        <EChart option={option} height={height} png={false} />
      </div>
      <p className="note" style={{ marginTop: 6 }}>{manual ? t("Skala manual (tebal = diubah dari standar PHR). ") : ""}{t("Skala mengikuti Standarisasi Template Log PHR WK Rokan; nilai di luar skala tidak tergambar (arahkan kursor untuk melihat angkanya). Remark diambil dari Riwayat Event. ECD ⓥ = prediksi model, tambahan di luar template.")}</p>
    </>
  );
}

/** Opsi ECharts log PHR (dipakai PhrLog dan PNG per kejadian). `mark` = [awal, akhir] kejadian (ms) untuk pita penanda. */
export function phrOption({ s, ms, has, hidden, events, y0, y1, step, height, mark, font = 11, pad = PAD, tracks = TRACKS }: { s: Record<string, any[]>; ms: number[]; has: Record<string, boolean>;
  hidden: Record<string, boolean>; events: any[]; y0: number; y1: number; step: number; height: number; mark?: [number, number]; font?: number; pad?: number; tracks?: Cv[][] }): any {
  const grid = W.map((w, i) => ({ left: `${LEFT[i]}%`, width: `${w}%`, top: pad, bottom: PAD, show: true, borderColor: "#9AA5B1", borderWidth: 1, backgroundColor: grad(TINT[i] + "26", TINT[i] + "08", true) }));
  const hhmm = (v: number) => { const d = new Date(v), h = wib(d.toISOString());
    return h === "00:00" || v === y0 ? `{b|${d.toLocaleDateString(lang === "en" ? "en-GB" : "id-ID", { timeZone: TZ, day: "2-digit", month: "short" })}}\n${h}` : h; };
  const yAxis = W.map((_, i) => ({ gridIndex: i, type: "value", inverse: true, min: y0, max: y1, interval: step, axisLine: { show: false }, axisTick: { show: false },
    axisLabel: i ? { show: false } : { inside: true, color: "#1B2430", fontSize: font, formatter: hhmm, rich: { b: { fontWeight: 700, fontSize: font, color: "#1B2430" } } },
    splitLine: { show: true, lineStyle: { color: "#D5DCE4" } }, axisPointer: { show: true, label: { show: false }, lineStyle: { color: "#5B6775" } } }));
  const xAxis: any[] = [], series: any[] = [];
  const ax = (g: number, min: number, max: number, lines = false) => xAxis.push({ gridIndex: g, type: "value", min, max, interval: (max - min) / 5, axisLine: { show: false },
    axisTick: { show: false }, axisLabel: { show: false }, splitLine: { show: lines, lineStyle: { color: "#EEF1F5" } }, axisPointer: { show: false } }) - 1;

  // Track I: bit depth sebagai angka di tiap garis waktu
  const d0 = ax(0, 0, 1), depth: any[] = [];
  for (let v = y0, i = 0; v <= y1; v += step) {
    while (i < ms.length - 1 && ms[i] < v) i++;
    const b = s.bit_depth?.[i];
    if (b != null && Math.abs(ms[i] - v) <= GAP) depth.push({ value: [0.97, v], label: { formatter: ft(b) } });
  }
  series.push({ type: "scatter", xAxisIndex: d0, yAxisIndex: 0, data: depth, symbolSize: 1, itemStyle: { color: "transparent" }, silent: true, clip: false,
    label: { show: true, position: "left", color: "#1B2430", fontSize: font, fontWeight: 600 } });

  tracks.forEach((tr, g) => {
    if (!tr.length) return;
    ax(g, 0, 1, g < 4);
    tr.forEach((c) => {
      if (!c.k || !has[c.k] || hidden[c.k]) return;
      const pts: any[] = []; let last = NaN;
      s[c.k].forEach((v, i) => { if (v == null) return; if (ms[i] - last > GAP) pts.push([null, last + 1]); pts.push([v * (c.f ?? 1), ms[i]]); last = ms[i]; });
      series.push({ type: "line", name: c.name, xAxisIndex: ax(g, c.min, c.max), yAxisIndex: g, data: pts, showSymbol: pts.length < 3, symbolSize: 3, clip: true, animation: false,
        lineStyle: { color: c.color, width: c.k === "ecd" ? 2 : 1.2, type: c.dash ? "dashed" : "solid" }, itemStyle: { color: c.color } });
    });
  });
  // Track V: Remark Operation dari Riwayat Event; teks yang jamnya berdekatan digeser ke bawah supaya tidak bertumpuk
  const px = (v: number) => (v - y0) / (y1 - y0) * (height - pad - PAD);
  let free = 0;
  const remarks = events.map((e) => ({ e, v: +new Date(e.onset) })).filter((x) => x.v >= y0 && x.v <= y1).sort((p, q) => p.v - q.v).map(({ e, v }) => {
    const full = `${wib(e.onset)} ${t(e.category)}${e.detail ? ": " + e.detail : ""}`, txt = full.length > 110 ? full.slice(0, 109) + "…" : full;
    const top = Math.max(px(v) - 7, free); free = top + Math.ceil(txt.length / 26) * Math.round(font * 1.2) + 5;
    return { value: [0.04, v], label: { formatter: txt, offset: [0, top - (px(v) - 7)] } };
  });
  series.push({ type: "scatter", xAxisIndex: xAxis.findIndex((x) => x.gridIndex === 4), yAxisIndex: 4, symbolSize: 6, itemStyle: { color: SKY }, silent: true, data: remarks,
    label: { show: true, position: [10, -4], align: "left", verticalAlign: "top", color: "#1B2430", fontSize: font, lineHeight: Math.round(font * 1.2), width: Math.round(165 * font / 11), overflow: "break" } });
  // PNG per kejadian (klien 25 Des): pita merah muda di rentang kejadian + garis di awalnya, di semua track
  if (mark) {
    const m1 = Math.max(mark[1], mark[0] + 60_000);
    W.forEach((_, g) => series.push({ type: "line", xAxisIndex: xAxis.findIndex((x) => x.gridIndex === g), yAxisIndex: g, data: [], silent: true,
      markArea: { silent: true, itemStyle: { color: "rgba(224,60,49,0.13)" }, data: [[{ yAxis: mark[0] }, { yAxis: m1 }]] },
      markLine: { silent: true, symbol: "none", label: { show: false },
        lineStyle: { color: RED, width: 1.5, type: "solid" }, data: [{ yAxis: mark[0] }] } }));
  }
  return { animation: false, backgroundColor: "#FFFFFF", grid, xAxis, yAxis, series, axisPointer: { link: [{ yAxisIndex: "all" }] },
    tooltip: { ...TIP, confine: true, axisPointer: { type: "line", axis: "y" }, formatter: (ps: any) => {
      const v = Number((Array.isArray(ps) ? ps[0] : ps)?.axisValue);
      if (!ms.length || !Number.isFinite(v)) return "";
      let i = ms.findIndex((m) => m >= v); if (i < 0) i = ms.length - 1; if (i > 0 && v - ms[i - 1] < ms[i] - v) i--;
      return `<b>${wib(s.t[i], true)}</b><br/>Bit Depth: <b>${ft(s.bit_depth?.[i])}</b> ft` + tracks.flat().filter((c) => c.k && has[c.k] && !hidden[c.k])
        .map((c) => `<br/><span style="color:${c.color}">●</span> ${c.name}: <b>${s[c.k!][i] == null ? "—" : n(s[c.k!][i] * (c.f ?? 1), c.d ?? 0)}</b> ${c.unit}`).join("");
    } } };
}
