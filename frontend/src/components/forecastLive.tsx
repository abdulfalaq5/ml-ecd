import { useMemo, useState, type ReactNode } from "react";
import { C, ft, LEVEL_COLOR, n, wib } from "../lib/fmt";
import { t } from "../lib/i18n";
import { area, runs } from "./forecast";
import { EChart } from "./ui";

/** ECD Forecast bergaya Live Monitor (klien 12 Des): track bertumpuk, aktual 3 jam → ramalan, semua skala di kiri, strip kedalaman di bawah. */
type Pal = Record<string, string>;
// batas bawah ungu: kuning dikira ECD virtual (oranye) oleh klien 12 Des
const DARK: Pal = { bg: "#0E141B", grid: "#1C2732", line: "#33414F", text: "#D6E0EA", muted: "#8594A3", tint: "rgba(255,154,60,0.05)",
  ecd: "#FF9A3C", meas: "#F4F7FA", mw: "#5AA2FF", fg: "#FF5D63", low: "#B9A2FF", safe: "#2BC275", flow: "#35D0E6", spp: "#F77FB0", rpm: "#4ADE80", wob: "#B18CFF", rop: "#8FA0B2", bit: "#F4F7FA", hole: "#5AA2FF" };
const LIGHT: Pal = { bg: "#FFFFFF", grid: "#EEF1F5", line: "#C9D2DB", text: C.text, muted: C.muted, tint: "rgba(232,113,10,0.04)",
  ecd: C.ecd, meas: "#1B2430", mw: C.mw, fg: C.fg, low: C.pp, safe: "#1E9E5A", flow: "#0E9AAE", spp: "#D63A7A", rpm: "#1E9E5A", wob: C.pp, rop: "#7A8694", bit: "#1B2430", hole: C.mw };

type Sc = { id: string; name: string; unit: string; color: string; track: number; d: number; inverse?: boolean };
const SCALES: Sc[] = [
  { id: "ppg", name: "ECD · MW · FG", unit: "ppg", color: "ecd", track: 0, d: 2 },
  { id: "flow", name: "Flow", unit: "gpm", color: "flow", track: 0, d: 0 },
  { id: "spp", name: "SPP", unit: "psi", color: "spp", track: 0, d: 0 },
  { id: "rpm", name: "RPM", unit: "rpm", color: "rpm", track: 1, d: 0 },
  { id: "wob", name: "WOB", unit: "klb", color: "wob", track: 1, d: 0 },
  { id: "rop", name: "ROP", unit: "ft/h", color: "rop", track: 1, d: 0 },
  { id: "md", name: t("Kedalaman"), unit: "ft", color: "hole", track: 2, d: 0, inverse: true },
  { id: "margin", name: "Margin", unit: "ppg", color: "fg", track: 2, d: 1 },
];
const OP: Record<string, [string, string]> = { drill: [t("Bor"), "#1E9E5A"], circ: [t("Sirkulasi"), "#2F6FD1"], sambung: [t("Sambung"), "#7A8694"], static: [t("Pompa mati"), "#4A5868"] };
const DIV = 5;                                   // semua skala 5 bagian: garis bantu satu track berimpit
const COL = 58, ms = (x: string) => new Date(x).getTime();

/** batas skala "bulat" dengan 5 bagian yang memuat lo–hi */
export function niceRange(lo: number, hi: number, minStep = 0): [number, number] {
  const raw = Math.max((hi - lo) / DIV, minStep, 1e-6), p = 10 ** Math.floor(Math.log10(raw));
  for (const k of [1, 2, 2.5, 5, 10, 20, 25, 50]) {
    const s = k * p, a = Math.floor(lo / s + 1e-9) * s;
    if (s >= minStep && a + DIV * s >= hi - 1e-9) return [Number(a.toFixed(6)), Number((a + DIV * s).toFixed(6))];
  }
  return [lo, hi];
}
const nums = (...a: any[]) => a.flatMap((x) => x || []).filter((v) => v != null && Number.isFinite(v)) as number[];

export function autoScales(r: any): Record<string, [number, number]> {
  const tl = r.timeline, h = r.history || {}, a = r.actual || {};
  const zero = (minStep: number, ...x: any[]): [number, number] => niceRange(0, Math.max(0, ...nums(...x)) * 1.1, minStep);
  // lonjakan sesaat (mis. WOB saat sambung pipa) tidak menentukan skala: persentil 98 aktual
  const p98 = (x: any) => { const v = nums(x).sort((i, j) => i - j); return v.length ? [v[Math.floor((v.length - 1) * 0.98)]] : []; };
  const core = nums(tl.ecd_circ_all, tl.mw, tl.ecd_p10, tl.ecd_p90, h.ecd_ok, h.ecd_v, a.ecd_ok);
  const lo = Math.min(...core), hi = Math.max(...core);
  // batas formasi ikut skala bila dekat; yang jauh tidak boleh memipihkan garis ECD
  const near = nums(tl.fg_bit, tl.fg_oh, tl.lower_md, tl.lower_bit).filter((v) => v > lo - 1.5 && v < hi + 2);
  const md = nums(tl.bit_depth, tl.hole_depth, h.bit_depth, h.hole_depth, a.bit_depth);
  const mg = nums(tl.margin_fg, tl.margin_pp);
  return {
    ppg: niceRange(Math.min(lo, ...near) - 0.1, Math.max(hi, ...near) + 0.1, 0.1),
    flow: zero(50, tl.flow, h.flow_in, a.flow_in), spp: zero(100, h.spp, a.spp), rpm: zero(10, tl.rpm, h.rpm, a.rpm), wob: zero(2, tl.wob, p98(h.wob), p98(a.wob)), rop: zero(10, tl.rop, p98(h.rop)),
    md: md.length ? niceRange(Math.min(...md), Math.max(...md), 5) : [0, 100], margin: mg.length ? niceRange(Math.min(0, ...mg), Math.max(0, ...mg), 0.1) : [0, 1],
  };
}

const at = (tms: number[], x: number, maxGap: number) => {
  if (!tms.length) return -1;
  let lo = 0, hi = tms.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (tms[m] <= x) lo = m; else hi = m; }
  const i = Math.abs(tms[lo] - x) <= Math.abs(tms[hi] - x) ? lo : hi;
  return Math.abs(tms[i] - x) <= maxGap ? i : -1;
};

export function liveOption(r: any, sc: Record<string, [number, number]>, off: Record<string, boolean>, dark: boolean) {
  const P = dark ? DARK : LIGHT, tl = r.timeline, h = r.history || { t: [] }, a = r.actual;
  const T = tl.t.map(ms) as number[], H = h.t.map(ms) as number[], A = (a?.t || []).map(ms) as number[];
  const cut = ms(r.t_cut), x0 = H.length ? Math.min(H[0], cut) : cut, x1 = T[T.length - 1];
  const on = SCALES.filter((s) => !off[s.id]);
  const ncol = Math.max(1, ...[0, 1, 2].map((k) => on.filter((s) => s.track === k).length));
  const left = ncol * COL + 8, tops = [112, 402, 568], hs = [248, 124, 124];        // px; strip operasi/alert di atas
  const grids = [{ left, right: 18, top: 30, height: 40 }, ...tops.map((top, i) => ({ left, right: 18, top, height: hs[i] }))];
  const yAxis: any[] = [{ gridIndex: 0, type: "category", inverse: true, data: [t("Operasi"), "Alert"], axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: P.muted, fontSize: 11 }, splitLine: { show: false } }];
  const yi: Record<string, number> = {};
  [0, 1, 2].forEach((k) => {
    const list = on.filter((s) => s.track === k);
    if (!list.length) yAxis.push({ gridIndex: k + 1, show: false, min: 0, max: 1 });
    list.forEach((s, j) => {
      yi[s.id] = yAxis.length; const col = P[s.color], [mn, mx] = sc[s.id], step = (mx - mn) / DIV;
      const dd = Math.max(s.d && step < 1 ? (Number((step * 10).toFixed(6)) % 1 ? 2 : 1) : 0, 0);
      yAxis.push({ gridIndex: k + 1, type: "value", position: "left", offset: j * COL, min: mn, max: mx, interval: step, inverse: !!s.inverse,
        name: `${s.id === "ppg" ? "ECD" : s.name}\n${s.unit}`, nameLocation: s.inverse ? "start" : "end", nameGap: 8, nameTextStyle: { color: col, fontSize: 11, fontWeight: 600, align: "right", lineHeight: 13 },
        axisLine: { show: true, lineStyle: { color: col, width: 2 } }, axisTick: { show: true, length: 4, lineStyle: { color: col } },
        axisLabel: { color: col, fontSize: 10.5, formatter: (v: number) => n(v, dd) }, splitLine: { show: j === 0, lineStyle: { color: P.grid } } });
    });
  });
  const iH = (x: number) => { const i = at(H, x, 300e3); return i >= 0 && x <= cut ? [h.hole_depth?.[i], h.bit_depth?.[i]] : null; };
  const iT = (x: number) => { const i = at(T, x, 300e3); return i >= 0 ? [tl.hole_depth[i], tl.bit_depth[i]] : null; };
  const clock = (x: number) => new Date(x + 7 * 3600e3).toISOString().slice(11, 16);
  const xAxis = grids.map((_, i) => ({ gridIndex: i, type: "time", min: x0, max: x1, axisLine: { lineStyle: { color: P.line } }, axisTick: { show: i === 3, lineStyle: { color: P.line } }, splitLine: { show: i > 0, lineStyle: { color: P.grid } },
    axisPointer: { label: { show: false } }, minInterval: 900e3, splitNumber: 10,
    axisLabel: i === 3 ? { hideOverlap: true, lineHeight: 15, formatter: (v: number) => { const d = iH(v) || iT(v) || [null, null]; return `{t|${clock(v)}}\n{h|${ft(d[0])}}\n{b|${ft(d[1])}}`; },
      rich: { t: { color: P.text, fontSize: 11, fontWeight: 600 }, h: { color: P.hole, fontSize: 10.5 }, b: { color: P.bit, fontSize: 10.5 } } } : { show: false } }));
  const S: any[] = [];
  const add = (id: string, o: any) => { if (id in yi) S.push({ animation: false, xAxisIndex: SCALES.find((s) => s.id === id)!.track + 1, yAxisIndex: yi[id], ...o }); };
  const z = (X: number[], v: any[] | undefined) => (v ? X.map((x, i) => [x, v[i]]) : []);
  const line = (id: string, data: any[], color: string, o: any = {}) => add(id, { type: "line", data, showSymbol: false, itemStyle: { color }, lineStyle: { color, width: 1.8 }, ...o });

  // strip: operasi & level alert
  const strip = (row: number, X: number[], v: any[], f: (k: any) => [string, string] | null) => {
    let s = 0;
    for (let i = 1; i <= v.length; i++) if (i === v.length || v[i] !== v[s]) {
      const k = f(v[s]); if (k) blocks.push({ value: [X[s], i === v.length ? X[i - 1] : X[i], row], name: k[0], itemStyle: { color: k[1] } }); s = i;
    }
  };
  const blocks: any[] = [];
  if (H.length) blocks.push({ value: [x0, cut, 0], name: t("Data aktual"), itemStyle: { color: P.line } });
  strip(0, T, tl.op, (k) => OP[k] || null);
  strip(1, T, tl.level || [], (k) => (LEVEL_COLOR[k] ? [k, LEVEL_COLOR[k]] : [t("tanpa PPFG"), P.line]));
  S.push({ type: "custom", xAxisIndex: 0, yAxisIndex: 0, data: blocks, encode: { x: [0, 1], y: 2 }, clip: true, animation: false, silent: true,
    renderItem: (p: any, api: any) => {
      const g = p.coordSys, u = api.coord([api.value(0), api.value(2)]), w = api.coord([api.value(1), api.value(2)]);
      const a0 = Math.max(u[0], g.x), a1 = Math.min(w[0], g.x + g.width); if (a1 <= a0) return null;
      const b = blocks[p.dataIndex], wide = a1 - a0 > b.name.length * 6.5 + 8;
      return { type: "rect", shape: { x: a0, y: u[1] - 8, width: Math.max(a1 - a0 - 1, 1), height: 16, r: 2 }, style: { fill: b.itemStyle.color },
        textContent: wide ? { style: { text: b.name, fill: "#fff", fontSize: 10.5, fontWeight: 600 } } : undefined, textConfig: { position: "inside" } };
    } });

  // track 1: ECD, window, flow, SPP
  const f2 = (i: number) => { const u = nums([tl.fg_bit?.[i], tl.fg_oh?.[i]]); return u.length ? Math.min(...u) : null; };
  const g2 = (i: number) => tl.lower_md?.[i] ?? tl.lower_oh?.[i] ?? tl.lower_bit?.[i] ?? null;
  if ("ppg" in yi) {
    const ax = { xAxisIndex: 1, yAxisIndex: yi.ppg };
    S.push(area("_safe", runs(T.length, (i) => { const b = g2(i), f = f2(i); return b == null || f == null || b >= f ? null : [[T[i], b], [T[i], f]]; }), P.safe, dark ? 0.16 : 0.12, ax));
    S.push(area("_band", runs(T.length, (i) => (tl.ecd_p10?.[i] == null || !tl.pumps[i] ? null : [[T[i], tl.ecd_p10[i]], [T[i], tl.ecd_p90[i]]])), P.ecd, dark ? 0.26 : 0.18, { ...ax, z: 1 }));
  }
  line("flow", [...z(H, h.flow_in), ...z(T, tl.flow)], P.flow, { lineStyle: { color: P.flow, width: 1.1, opacity: 0.6 } });
  line("spp", z(H, h.spp), P.spp, { lineStyle: { color: P.spp, width: 1.1, opacity: 0.6 } });
  line("ppg", z(T, T.map((_, i) => f2(i))), P.fg, { lineStyle: { color: P.fg, width: 2 } });
  line("ppg", z(T, T.map((_, i) => g2(i))), P.low, { lineStyle: { color: P.low, width: 1.6, type: "dashed" } });
  line("ppg", [...z(H, h.mw), ...z(T, tl.mw)], P.mw, { lineStyle: { color: P.mw, width: 2 } });
  const meas = (X: number[], v: any[]) => X.map((x, i) => [x, v[i]]).filter((p) => p[1] != null);
  const mh = h.ecd_ok ? meas(H, h.ecd_ok) : [], ma = a?.ecd_ok ? meas(A, a.ecd_ok) : [];
  // ECD aktual jarang (update tiap beberapa menit): garis putus bila jeda > 6 menit, supaya sambungan pipa tidak tersambung
  const gaps = (m: any[][]) => m.flatMap((p, i) => (i && p[0] - m[i - 1][0] > 360e3 ? [[m[i - 1][0] + 1, null], p] : [p]));
  for (const m of [mh, ma]) line("ppg", gaps(m), P.meas, { showSymbol: true, symbol: "circle", symbolSize: 3, lineStyle: { color: P.meas, width: 1 }, z: 6, silent: true });
  line("ppg", z(H, h.ecd_v), P.ecd, { lineStyle: { color: P.ecd, width: 3.4 }, z: 5 });
  line("ppg", z(T, tl.ecd), P.ecd, { lineStyle: { color: P.ecd, width: 2.8 }, z: 5 });
  // angka ECD sepanjang garis, seperti angka PWD di layar rig
  const step = (x1 - x0) / 16, tag: any[] = [];
  for (let x = x0 + step / 2; x < x1 - step * 1.6; x += step) {
    const past = x < cut, src = past ? mh : T.map((v, i) => [v, tl.op[i] === "sambung" || tl.op[i] === "static" ? null : tl.ecd[i]]).filter((q) => q[1] != null);
    const i = at(src.map((q) => q[0] as number), x, step / 2); if (i >= 0) tag.push({ value: src[i], label: { color: past ? P.meas : P.ecd } });
  }
  add("ppg", { type: "scatter", data: tag, symbolSize: 1, silent: true, z: 6, label: { show: true, position: "top", distance: 7, fontSize: 10.5, fontWeight: 600, textBorderColor: P.bg, textBorderWidth: 3, formatter: (p: any) => n(p.value[1]) } });

  // nama garis langsung di grafik (klien: "kurva merah / kuning itu apa?")
  const names = (id: string, X: number, list: [string, any[], string, string][]) => add(id, { type: "scatter", symbolSize: 1, silent: true, z: 7, data: list.flatMap(([text, v, c, position]) => {
    const i = v.reduce((k: number, y: any, j: number) => (y != null && T[j] <= X ? j : k), -1);
    return i < 0 ? [] : [{ value: [T[i], v[i]], label: { show: true, formatter: text, color: c, position, distance: 6, align: "right", fontSize: 11, fontWeight: 700, textBorderColor: P.bg, textBorderWidth: 3 } }];
  }) });
  const circ = T.map((_, i) => (tl.op[i] === "sambung" || tl.op[i] === "static" ? null : tl.ecd[i]));
  names("ppg", x1 - (x1 - x0) * 0.005, [["FG min", T.map((_, i) => f2(i)), P.fg, "top"], [t("batas PP / SFG"), T.map((_, i) => g2(i)), P.low, "bottom"], ["MW", tl.mw, P.mw, "bottom"], [`ECD ⓥ ${n(nums(circ).slice(-1)[0])}`, circ, P.ecd, "top"]]);

  // FG jauh di atas skala ECD: sebut nilainya, jangan memipihkan garis ECD
  const fgs = nums(T.map((_, i) => f2(i))), top = sc.ppg[1];
  if (fgs.length && Math.min(...fgs) > top) add("ppg", { type: "scatter", symbolSize: 1, silent: true, z: 7, data: [{ value: [x1 - (x1 - x0) * 0.005, top], label: { show: true, position: "bottom", distance: 4, align: "right", color: P.fg, fontSize: 11, fontWeight: 700, textBorderColor: P.bg, textBorderWidth: 3,
    formatter: t("FG min {p0}–{p1} ppg ↑ di atas skala", { p0: n(Math.min(...fgs)), p1: n(Math.max(...fgs)) }) } }] });

  // track 2 & 3
  line("rop", [...z(H, h.rop), ...z(T, tl.rop)], P.rop, { lineStyle: { color: P.rop, width: 1 }, areaStyle: { color: P.rop, opacity: 0.35 }, z: 1 });
  line("rpm", [...z(H, h.rpm), ...z(T, tl.rpm)], P.rpm); line("wob", [...z(H, h.wob), ...z(T, tl.wob)], P.wob);
  line("md", [...z(H, h.hole_depth), ...z(T, tl.hole_depth)], P.hole, { lineStyle: { color: P.hole, width: 2.4 } });
  line("md", [...z(H, h.bit_depth), ...z(T, tl.bit_depth)], P.bit, { lineStyle: { color: P.bit, width: 1.6, type: "dashed" } });
  line("margin", z(T, tl.margin_fg), P.fg); line("margin", z(T, tl.margin_pp), P.low);
  names("margin", x1 - (x1 - x0) * 0.005, [["FG min − ECD", tl.margin_fg || [], P.fg, "top"], [t("ECD − batas PP / SFG"), tl.margin_pp || [], P.low, "top"]]);
  if (nums(tl.margin_fg, tl.margin_pp).length) add("margin", { type: "line", data: [[cut, 0], [x1, 0]], showSymbol: false, silent: true, lineStyle: { color: P.muted, width: 1, type: "dotted" } });
  if (a) for (const [id, k] of [["flow", "flow_in"], ["spp", "spp"], ["rpm", "rpm"], ["wob", "wob"], ["md", "bit_depth"]] as const)
    line(id, z(A, a[k]), P[id === "md" ? "bit" : id], { lineStyle: { color: P[id === "md" ? "bit" : id], width: 1, type: "dotted", opacity: 0.75 } });

  // garis mulai ramalan di semua track; digantung pada seri kosong supaya tidak ikut mati bersama channel
  [1, 2, 3].forEach((g) => S.push({ type: "line", xAxisIndex: g, yAxisIndex: yAxis.findIndex((y) => y.gridIndex === g), data: [], silent: true,
    markLine: { symbol: "none", animation: false, lineStyle: { color: P.ecd, type: "dashed", width: 1.5 }, label: { show: g === 1, position: "insideEndTop", rotate: 0, align: "left", offset: [6, 12], formatter: t("RAMALAN →"), color: P.ecd, fontSize: 11, fontWeight: 700 }, data: [{ xAxis: cut }] },
    markArea: { silent: true, itemStyle: { color: P.tint }, data: [[{ xAxis: cut }, { xAxis: x1 }]] } }));

  const tip = (ps: any) => {
    const x = (Array.isArray(ps) ? ps[0] : ps)?.axisValue; if (x == null) return "";
    const row = (l: string, v: any, c: string, u: string, d = 2) => (v == null ? "" : `<br/><span style="color:${c}">●</span> ${l}: <b>${n(v, d)}</b> ${u}`);
    const past = x < cut, i = at(past ? H : T, x, 600e3), k = A.length ? at(A, x, 120e3) : -1; if (i < 0) return "";
    const q = past ? h : tl, g = (key: string) => q[key]?.[i];
    const im = past ? at(mh.map((m) => m[0] as number), x, 600e3) : -1;
    return `<b>${wib(new Date(x).toISOString(), true)}</b> · ${past ? t("aktual") : `${t("ramalan")} · ${OP[tl.op[i]]?.[0] || ""}`}`
      + (past ? row(t("ECD aktual (PWD)"), im >= 0 ? mh[im][1] : null, P.meas, "ppg") + row("ECD ⓥ", h.ecd_v?.[i], P.ecd, "ppg") : row("ECD ⓥ", tl.ecd[i], P.ecd, tl.ecd_p10?.[i] != null ? `ppg (P10–P90 ${n(tl.ecd_p10[i])}–${n(tl.ecd_p90[i])})` : "ppg"))
      + row("MW", g("mw"), P.mw, "ppg") + (past ? "" : row("FG min", f2(i), P.fg, "ppg") + row(t("Batas bawah max(PP,SFG)"), g2(i), P.low, "ppg") + row("FG min − ECD", tl.margin_fg?.[i], P.fg, "ppg") + row(t("ECD − batas PP / SFG"), tl.margin_pp?.[i], P.low, "ppg"))
      + row("Flow", g(past ? "flow_in" : "flow"), P.flow, "gpm", 0) + (past ? row("SPP", g("spp"), P.spp, "psi", 0) : "") + row("RPM", g("rpm"), P.rpm, "", 0) + row("WOB", g("wob"), P.wob, "klb", 1) + row("ROP", g("rop"), P.rop, "ft/h", 0)
      + row("Hole", g("hole_depth"), P.hole, "ft", 0) + row("Bit", g("bit_depth"), P.bit, "ft", 0)
      + (k >= 0 ? `<br/><i>${t("data asli")}</i>` + row(t("ECD aktual (PWD)"), a.ecd_ok?.[k], P.meas, "ppg") + row("Flow", a.flow_in?.[k], P.flow, "gpm", 0) + row("Bit", a.bit_depth?.[k], P.bit, "ft", 0) : "");
  };
  return {
    animation: false, backgroundColor: P.bg, textStyle: { color: P.text }, grid: grids, xAxis, yAxis, series: S,
    axisPointer: { link: [{ xAxisIndex: "all" }], lineStyle: { color: P.muted } },
    tooltip: { trigger: "axis", backgroundColor: dark ? "#16202B" : "#FFFFFF", borderColor: P.line, textStyle: { color: P.text, fontSize: 12 }, axisPointer: { type: "line" }, formatter: tip, confine: true },
    graphic: [["WIB", P.text], ["Hole ft", P.hole], ["Bit ft", P.bit]].map(([s, c], i) => ({ type: "text", left: 10, top: 701 + i * 15, style: { text: s, fill: c, font: "600 11px sans-serif" } })),
    dataZoom: [{ type: "slider", xAxisIndex: [0, 1, 2, 3], bottom: 6, height: 16, left, right: 18, filterMode: "none", borderColor: P.line, backgroundColor: "transparent", fillerColor: dark ? "rgba(90,162,255,0.25)" : "rgba(47,111,209,0.15)", showDataShadow: false, showDetail: false, brushSelect: false, handleStyle: { color: P.mw } }],
  };
}

const KEY = "ecd_fc_theme";
export function ForecastLive({ r, title, children }: { r: any; title: string; children?: ReactNode }) {
  const [dark, setDark] = useState(() => { try { return localStorage.getItem(KEY) !== "light"; } catch { return true; } });
  const [off, setOff] = useState<Record<string, boolean>>({});
  const [edit, setEdit] = useState<Record<string, [string, string]>>({});
  const P = dark ? DARK : LIGHT;
  const auto = useMemo(() => autoScales(r), [r]);
  const sc = useMemo(() => Object.fromEntries(SCALES.map((s) => {
    const e = edit[s.id], v = e?.map((x, i) => (x.trim() === "" || Number.isNaN(Number(x)) ? auto[s.id][i] : Number(x))) as [number, number] | undefined;
    return [s.id, v && v[1] > v[0] ? v : auto[s.id]];
  })), [auto, edit]);
  const closed = useMemo(() => r.timeline.t.some((_: string, i: number) => {
    const tl = r.timeline, u = nums([tl.fg_bit?.[i], tl.fg_oh?.[i]]), b = tl.lower_md?.[i] ?? tl.lower_oh?.[i] ?? tl.lower_bit?.[i];
    return u.length > 0 && b != null && b >= Math.min(...u);
  }), [r]);
  const option = useMemo(() => liveOption(r, sc, off, dark), [r, sc, off, dark]);
  const theme = (d: boolean) => { setDark(d); try { localStorage.setItem(KEY, d ? "dark" : "light"); } catch { /* */ } };
  const set = (id: string, i: 0 | 1, v: string) => setEdit((o) => { const c = [...(o[id] || ["", ""])] as [string, string]; c[i] = v; return { ...o, [id]: c }; });
  const key = (c: string, l: string, dash = false) => <span key={l} className="fcl-key"><i style={{ borderTop: `${dash ? "2px dashed" : "3px solid"} ${c}` }} />{l}</span>;
  return (
    <div className={"fcl" + (dark ? " dark" : "")} style={{ background: P.bg, color: P.text }}>
      <div className="row"><b>{title}</b><span className="fcl-mut small">{wib(r.t_cut, true)} → {wib(r.summary.end, true)}</span><span className="sp" />
        <div className="segs"><button className={"seg" + (dark ? " on" : "")} onClick={() => theme(true)}>{t("Gelap")}</button><button className={"seg" + (dark ? "" : " on")} onClick={() => theme(false)}>{t("Terang")}</button></div></div>
      {children}
      <div className="fcl-body">
        <div className="fcl-side">
          <div className="fcl-h"><span>CHANNEL</span><span>MIN</span><span>MAX</span></div>
          {SCALES.map((s) => (
            <div key={s.id} className="fcl-ch" style={{ opacity: off[s.id] ? 0.45 : 1 }}>
              <label><input type="checkbox" checked={!off[s.id]} onChange={() => setOff({ ...off, [s.id]: !off[s.id] })} /><i style={{ background: P[s.color] }} /><span>{s.name} <small>{s.unit}</small></span></label>
              {([0, 1] as const).map((i) => <input key={i} type="number" step="any" aria-label={`${s.name} ${i ? "max" : "min"}`} value={edit[s.id]?.[i] ?? ""} placeholder={String(auto[s.id][i])} onChange={(e) => set(s.id, i, e.target.value)} />)}
            </div>))}
          <button onClick={() => { setEdit({}); setOff({}); }}>{t("Skala otomatis")}</button>
          <div className="fcl-keys">{key(P.meas, t("ECD aktual (PWD)"))}{key(P.ecd, t("ECD ⓥ virtual / ramalan"))}{key(P.ecd + "66", "P10–P90")}{key(P.mw, "MW")}{key(P.fg, t("FG min (batas loss)"))}{key(P.low, t("Batas bawah max(PP,SFG)"), true)}{key(P.safe + "66", t("Window aman"))}</div>
          {closed && <p className="small" style={{ color: P.fg, margin: "6px 0 0" }}>{t("Window tertutup: batas bawah tertinggi open hole di atas FG terendah, jadi tidak ada satu ECD yang aman untuk seluruh open hole.")}</p>}
          <p className="fcl-mut small">{t("ECD ⓥ sebelum jam mulai = yang tampil di Live Monitor (dikalibrasi ke PWD). Panel bawah: margin = jarak ECD ke batas, bukan nilai FG.")}</p>
          <p className="fcl-mut small">{t("SPP hanya aktual, belum diramalkan.")}{r.actual ? " " + t("Garis titik-titik = data asli sesudah jam mulai.") : ""}</p>
        </div>
        <div style={{ minWidth: 0 }}><EChart option={option} height={782} bg={P.bg} /></div>
      </div>
    </div>
  );
}
