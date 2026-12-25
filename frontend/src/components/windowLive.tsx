/** Klien 25 Des: mud weight window realtime per kedalaman di Live Monitor — "pegangan monitoring realtime depth base", dengan
 *  ECD terukur (PWD) dan ECD ⓥ sepanjang section, posisi bit, dan FG min di depan bit ("bentar lagi menuju FG min 10,2"). */
import { useMemo } from "react";
import { api } from "../lib/api";
import { useFetch } from "../lib/ctx";
import { C, ft, n, wib } from "../lib/fmt";
import { t } from "../lib/i18n";
import { area, runs } from "./forecast";
import { AX, EChart, Err, TIP } from "./ui";

const SAFE = "#1E9E5A";

export function WindowLive({ wellId, live }: { wellId: number; live: boolean }) {
  const { data: d, err } = useFetch<any>(() => (wellId ? api.get(`/wells/${wellId}/window-live`) : null), [wellId], live ? 60000 : undefined);
  const option = useMemo(() => {
    if (!d || d.empty || !d.profile) return null;
    const p = d.profile, N = p.md.length;
    const low = p.md.map((_: number, i: number) => (p.pp[i] == null && p.sfg[i] == null ? null : Math.max(p.pp[i] ?? -1, p.sfg[i] ?? -1)));
    const col = (arr: any[]) => p.md.map((m: number, i: number) => [arr[i], m]);
    const pw = d.pwd, ev = d.ecdv, fa = d.fg_ahead;
    const gapLine = (x: any) => (x ? x.md.flatMap((m: number, i: number) => (i > 0 && m - x.md[i - 1] > x.bin_ft * 3 ? [[null, null], [x.med[i], m]] : [[x.med[i], m]])) : []);
    const vals = [...p.fg_min, ...low, ...(pw?.p90 || []), ...(pw?.p10 || []), ...(ev?.med || []), ...(d.mw?.mw || []), d.mw_now].filter((v: any) => v != null && v > 5 && v < 22) as number[];
    const lo = Math.max(4, Math.floor(Math.min(...vals, (d.mw_now ?? 9) - 1))), hi = Math.ceil(Math.max(...vals.filter((v) => v < 18), (d.mw_now ?? 9) + 2) + 0.5);
    const ln = (name: string, data: any[], color: string, width = 2, type = "solid", o: any = {}) => ({ name, type: "line", data, showSymbol: false, connectNulls: false, lineStyle: { color, width, type }, itemStyle: { color }, ...o });
    const PWN = t("ECD terukur (PWD)"), EVN = t("ECD ⓥ"), FAN = t("FG min di depan bit");
    const marks = [
      ...(d.shoe_md != null ? [{ yAxis: d.shoe_md, label: { formatter: t("shoe {p0} ft", { p0: ft(d.shoe_md) }), position: "insideStartTop" }, lineStyle: { color: "#7A8694", type: "dotted" } }] : []),
      { yAxis: d.bit, label: { formatter: t("bit {p0} ft", { p0: ft(d.bit) }), position: "insideStartTop", color: "#1F4E79", fontWeight: 600 }, lineStyle: { color: "#1F4E79", width: 1.5 } },
      ...(d.sensor_md != null && d.pwd_offset_ft ? [{ yAxis: d.sensor_md, label: { formatter: t("sensor PWD {p0} ft", { p0: ft(d.sensor_md) }), position: "insideEndTop" }, lineStyle: { color: "#9AA5B1", type: "dashed" } }] : []),
    ];
    const lastPw = pw?.last;
    return {
      animation: false, grid: { left: 58, right: 24, top: 56, bottom: 44 },
      legend: { top: 0, left: 0, textStyle: { fontSize: 11 }, data: [t("Window aman"), "PP", "SFG", "FG", "MW", ...(pw ? [PWN] : []), ...(ev ? [EVN] : []), ...(fa ? [FAN] : [])] },
      tooltip: { ...TIP, trigger: "axis", axisPointer: { type: "line", axis: "y" }, formatter: (ps: any[]) => {
        const y = ps[0]?.axisValue; const i = p.md.reduce((b: number, m: number, k: number) => (Math.abs(m - y) < Math.abs(p.md[b] - y) ? k : b), 0);
        const at = (x: any) => { if (!x) return null; let b = -1; x.md.forEach((m: number, k: number) => { if (Math.abs(m - y) <= x.bin_ft && (b < 0 || Math.abs(m - y) < Math.abs(x.md[b] - y))) b = k; }); return b < 0 ? null : x.med[b]; };
        const r = (l: string, v: any, c: string) => (v == null ? "" : `<br/><span style="color:${c}">●</span> ${l}: <b>${n(v)}</b>`);
        return `<b>${ft(p.md[i])} ft MD</b>${r("FG", p.fg_min[i], C.fg)}${r("SFG", p.sfg[i], C.sfg)}${r("PP", p.pp[i], C.pp)}${r(PWN, at(pw), "#1B2430")}${r(EVN, at(ev), C.ecd)}`;
      } },
      xAxis: { type: "value", min: lo, max: hi, interval: hi - lo > 10 ? 2 : 1, name: t("Densitas ekuivalen (ppg)"), nameLocation: "middle", nameGap: 26, ...AX },
      yAxis: { type: "value", inverse: true, min: Math.floor(p.md[0]), max: Math.ceil(p.md[N - 1]), name: t("MD ft"), nameLocation: "start", ...AX },
      series: [
        area("_low", runs(N, (i) => (low[i] == null ? null : [[lo, p.md[i]], [low[i], p.md[i]]])), C.pp, 0.07),
        area("_loss", runs(N, (i) => (p.fg_min[i] == null ? null : [[p.fg_min[i], p.md[i]], [hi, p.md[i]]])), C.fg, 0.08),
        area(t("Window aman"), runs(N, (i) => (low[i] == null || p.fg_min[i] == null || low[i] >= p.fg_min[i] ? null : [[low[i], p.md[i]], [p.fg_min[i], p.md[i]]])), SAFE, 0.18),
        ln("PP", col(p.pp), C.pp), ln("SFG", col(p.sfg), C.sfg, 2, "dashed"),
        ln("FG", col(p.fg_min), C.fg, 2.4, "solid", { markLine: { symbol: "none", silent: true, label: { fontSize: 10, color: C.muted }, data: marks } }),
        ...(d.mw?.md?.length ? [{ ...ln("MW", d.mw.md.map((m: number, i: number) => [d.mw.mw[i], m]), C.mw, 2.4), step: "end" }]
          : d.mw_now != null ? [ln("MW", [[d.mw_now, p.md[0]], [d.mw_now, d.bit]], C.mw, 2.4)] : []),
        ...(pw ? [area(PWN, runs(pw.md.length, (i) => (i > 0 && pw.md[i] - pw.md[i - 1] > pw.bin_ft * 3 ? null : [[pw.p10[i], pw.md[i]], [pw.p90[i], pw.md[i]]])), "#1B2430", 0.14, { z: 4 }),
          ln(PWN, gapLine(pw), "#1B2430", 2.8, "solid", { z: 6 })] : []),
        ...(ev ? [ln(EVN, gapLine(ev), C.ecd, 2, "dashed", { z: 5 })] : []),
        ...(lastPw ? [{ name: "_pwlast", type: "scatter", z: 7, silent: true, data: [{ value: [lastPw.ecd, lastPw.md], symbolSize: 10, itemStyle: { color: "#1B2430", borderColor: "#fff", borderWidth: 2 },
          label: { show: true, position: "right", formatter: t("PWD terakhir {p0} · {p1}", { p0: n(lastPw.ecd), p1: wib(lastPw.t) }), fontSize: 11, color: "#1B2430" } }] }] : []),
        ...(fa ? [{ name: FAN, type: "scatter", z: 8, symbol: "triangle", symbolRotate: 90, itemStyle: { color: C.fg }, data: [{ value: [fa.fg, fa.md], symbolSize: 13, itemStyle: { color: C.fg },
          label: { show: true, position: "left", formatter: t("FG min {p0} @ {p1} ft · {p2} ft di depan bit", { p0: n(fa.fg), p1: ft(fa.md), p2: ft(fa.dist) }), fontSize: 11, fontWeight: 600, color: C.fg,
            backgroundColor: "#fff", padding: [2, 4], borderRadius: 3 } }] }] : []),
      ],
    };
  }, [d]);
  if (!wellId) return null;
  return (
    <div className="card">
      <div className="row" style={{ alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
        <h3 style={{ margin: 0 }}>{t("Mud weight window realtime (per kedalaman)")}</h3>
        {d && !d.empty && <span className="muted small">
          {d.ppfg ? t("PPFG v{p0} {p1}", { p0: d.ppfg.version, p1: d.ppfg.status }) : t("PPFG belum approved")}
          {d.hole_size ? ` · ${d.hole_size}"` : ""} · {t("data s/d {p0}", { p0: wib(d.data_end, true) })}{live ? ` · ${t("refresh 1 menit")}` : ""}</span>}
      </div>
      <Err e={err} />
      {d?.empty && <p className="muted small">{t("Belum ada data time-based untuk sumur ini.")}</p>}
      {d && !d.empty && !d.profile && <p className="muted small">{t("Belum ada PPFG: window per kedalaman belum bisa digambar.")}</p>}
      {option && <EChart option={option} height={560} />}
      {d && !d.empty && <p className="note">
        {d.fg_ahead ? t("FG min di depan bit: {p0} ppg @ {p1} ft ({p2} ft lagi; FG di bit {p3}).", { p0: n(d.fg_ahead.fg), p1: ft(d.fg_ahead.md), p2: ft(d.fg_ahead.dist), p3: n(d.fg_ahead.fg_bit) }) + " " : ""}
        {t("Garis hitam = median ECD terukur per 10 ft (pita P10–P90), oranye putus-putus = ECD ⓥ; keduanya di kedalaman sensor PWD (bit − {p0} ft), hanya saat pompa hidup dan bit di dasar.", { p0: n(d.pwd_offset_ft, 0) })}
      </p>}
    </div>
  );
}
