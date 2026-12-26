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
    const pw = d.pwd, ev = d.ecdv, fa = d.fg_ahead, la = d.lookahead && !d.lookahead.empty ? d.lookahead : null;
    const gapLine = (x: any) => (x ? x.md.flatMap((m: number, i: number) => (i > 0 && m - x.md[i - 1] > x.bin_ft * 3 ? [[null, null], [x.med[i], m]] : [[x.med[i], m]])) : []);
    const vals = [...p.fg_min, ...low, ...(pw?.p90 || []), ...(pw?.p10 || []), ...(ev?.med || []), ...(d.mw?.mw || []), ...(la?.p90 || []), ...(la?.p10 || []), d.mw_now].filter((v: any) => v != null && v > 5 && v < 22) as number[];
    const lo = Math.max(4, Math.floor(Math.min(...vals, (d.mw_now ?? 9) - 1))), hi = Math.ceil(Math.max(...vals.filter((v) => v < 18), (d.mw_now ?? 9) + 2) + 0.5);
    const ln = (name: string, data: any[], color: string, width = 2, type = "solid", o: any = {}) => ({ name, type: "line", data, showSymbol: false, connectNulls: false, lineStyle: { color, width, type }, itemStyle: { color }, ...o });
    const PWN = t("ECD terukur (PWD)"), EVN = t("ECD ⓥ"), FAN = t("FG min di depan bit"), LAN = t("Ramalan {p0} jam (P10–P90)", { p0: n(la?.hours ?? 4, 0) });
    const marks = [
      ...(d.shoe_md != null ? [{ yAxis: d.shoe_md, label: { formatter: t("shoe {p0} ft", { p0: ft(d.shoe_md) }), position: "insideStartTop" }, lineStyle: { color: "#7A8694", type: "dotted" } }] : []),
      { yAxis: d.bit, label: { formatter: t("bit {p0} ft", { p0: ft(d.bit) }), position: "insideStartTop", color: "#1F4E79", fontWeight: 600 }, lineStyle: { color: "#1F4E79", width: 1.5 } },
      ...(d.sensor_md != null && d.pwd_offset_ft ? [{ yAxis: d.sensor_md, label: { formatter: t("sensor PWD {p0} ft", { p0: ft(d.sensor_md) }), position: "insideEndTop" }, lineStyle: { color: "#9AA5B1", type: "dashed" } }] : []),
    ];
    const lastPw = pw?.last;
    const co = la?.corridor && !la.corridor.empty ? la.corridor : null;
    const CON = co ? t("Batas koridor (FG − {p0})", { p0: n(co.margin, 2) }) : "";
    return {
      animation: false, grid: { left: 58, right: 24, top: 74, bottom: 44 },
      legend: { top: 0, left: 0, textStyle: { fontSize: 11 }, data: [t("Window aman"), "PP", "SFG", "FG", "MW", ...(pw ? [PWN] : []), ...(ev ? [EVN] : []), ...(la ? [LAN] : []), ...(co ? [CON] : []), ...(fa ? [FAN] : [])] },
      tooltip: { ...TIP, trigger: "axis", axisPointer: { type: "line", axis: "y" }, formatter: (ps: any[]) => {
        const y = ps[0]?.axisValue; const i = p.md.reduce((b: number, m: number, k: number) => (Math.abs(m - y) < Math.abs(p.md[b] - y) ? k : b), 0);
        const at = (x: any) => { if (!x) return null; let b = -1; x.md.forEach((m: number, k: number) => { if (Math.abs(m - y) <= x.bin_ft && (b < 0 || Math.abs(m - y) < Math.abs(x.md[b] - y))) b = k; }); return b < 0 ? null : x.med[b]; };
        const r = (l: string, v: any, c: string) => (v == null ? "" : `<br/><span style="color:${c}">●</span> ${l}: <b>${n(v)}</b>`);
        return `<b>${ft(p.md[i])} ft MD</b>${r("FG", p.fg_min[i], C.fg)}${r("SFG", p.sfg[i], C.sfg)}${r("PP", p.pp[i], C.pp)}${r(PWN, at(pw), "#1B2430")}${r(EVN, at(ev), C.ecd)}${la ? (() => { let b = -1; la.md.forEach((m: number, k: number) => { if (Math.abs(m - y) <= 10 && (b < 0 || Math.abs(m - y) < Math.abs(la.md[b] - y))) b = k; });
          return b < 0 ? "" : `<br/><span style="color:${C.ecd}">●</span> ${LAN}: <b>${n(la.ecd[b])}</b> (${n(la.p10[b])}–${n(la.p90[b])}) · +${n(la.h[b], 1)} ${t("jam")}`; })() : ""}`;
      } },
      xAxis: { type: "value", min: lo, max: hi, interval: hi - lo > 10 ? 2 : 1, name: t("Densitas ekuivalen (ppg)"), nameLocation: "middle", nameGap: 26, ...AX },
      yAxis: { type: "value", inverse: true, min: Math.floor(p.md[0]), max: Math.ceil(p.md[N - 1]), name: t("MD ft"), nameLocation: "start", ...AX },
      series: [
        area("_low", runs(N, (i) => (low[i] == null ? null : [[lo, p.md[i]], [low[i], p.md[i]]])), C.pp, 0.07),
        area("_loss", runs(N, (i) => (p.fg_min[i] == null ? null : [[p.fg_min[i], p.md[i]], [hi, p.md[i]]])), C.fg, 0.08),
        area(t("Window aman"), runs(N, (i) => (low[i] == null || p.fg_min[i] == null || low[i] >= p.fg_min[i] ? null : [[low[i], p.md[i]], [p.fg_min[i], p.md[i]]])), SAFE, 0.18),
        ln("PP", col(p.pp), C.pp), ln("SFG", col(p.sfg), C.sfg, 2, "dashed"),
        // klien 26 Des: koridor steering = ECD P90 harus di kiri garis ini (FG min − 0,15 ppg)
        ...(co ? [ln(CON, col(p.fg_min.map((v: any) => (v == null ? null : v - co.margin))), C.fg, 1.4, "dotted", { z: 3 })] : []),
        ln("FG", col(p.fg_min), C.fg, 2.4, "solid", { markLine: { symbol: "none", silent: true, label: { fontSize: 10, color: C.muted }, data: marks } }),
        ...(d.mw?.md?.length ? [{ ...ln("MW", d.mw.md.map((m: number, i: number) => [d.mw.mw[i], m]), C.mw, 2.4), step: "end" }]
          : d.mw_now != null ? [ln("MW", [[d.mw_now, p.md[0]], [d.mw_now, d.bit]], C.mw, 2.4)] : []),
        ...(pw ? [area(PWN, runs(pw.md.length, (i) => (i > 0 && pw.md[i] - pw.md[i - 1] > pw.bin_ft * 3 ? null : [[pw.p10[i], pw.md[i]], [pw.p90[i], pw.md[i]]])), "#1B2430", 0.14, { z: 4 }),
          ln(PWN, gapLine(pw), "#1B2430", 2.8, "solid", { z: 6 })] : []),
        ...(ev ? [ln(EVN, gapLine(ev), C.ecd, 2, "dashed", { z: 5 })] : []),
        // klien 26 Des: look-ahead otomatis (parameter 1 jam terakhir, 4 jam) di depan bit; satu kedalaman → pita tipis
        ...(la ? [area(LAN, la.md.length > 1 ? runs(la.md.length, (i) => [[la.p10[i], la.md[i]], [la.p90[i], la.md[i]]])
            : [[[[la.p10[0], la.md[0] - 4], [la.p90[0], la.md[0] - 4]], [[la.p10[0], la.md[0] + 4], [la.p90[0], la.md[0] + 4]]]], C.ecd, 0.28, { z: 4 }),
          ln(LAN, la.md.map((m: number, i: number) => [la.ecd[i], m]), C.ecd, 3, "solid", { z: 6, showSymbol: la.md.length < 2 }),
          ...([la.touch, la.near].filter(Boolean).slice(0, 1).map((h: any) => ({ name: "_lahit", type: "scatter", z: 9, silent: true, data: [{ value: [h.p90, h.md], symbol: "diamond", symbolSize: 13,
            itemStyle: { color: h.kind === "touch" ? C.fg : "#E0A800", borderColor: "#fff", borderWidth: 1.5 },
            label: { show: true, position: "right", fontSize: 11, fontWeight: 700, color: h.kind === "touch" ? C.fg : "#9A6700", backgroundColor: "#FFFFFFE6", padding: [1, 4], borderRadius: 3,
              formatter: (h.kind === "touch" ? t("P90 menyentuh FG @ {p0} ft · ±{p1} jam") : t("P90 ≥ FG − {p2} @ {p0} ft · ±{p1} jam")).replace("{p0}", ft(h.md)).replace("{p1}", n(h.hours, 1)).replace("{p2}", n(la.margin, 2)) } }] }))),
        ] : []),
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
      {d?.lookahead && <LookBanner la={d.lookahead} />}
      {d?.lookahead?.corridor && <Corridor co={d.lookahead.corridor} />}
      {option && <EChart option={option} height={560} />}
      {d && !d.empty && <p className="note">
        {d.fg_ahead ? t("FG min di depan bit: {p0} ppg @ {p1} ft ({p2} ft lagi; FG di bit {p3}).", { p0: n(d.fg_ahead.fg), p1: ft(d.fg_ahead.md), p2: ft(d.fg_ahead.dist), p3: n(d.fg_ahead.fg_bit) }) + " " : ""}
        {t("Garis hitam = median ECD terukur per 10 ft (pita P10–P90), oranye putus-putus = ECD ⓥ; keduanya di kedalaman sensor PWD (bit − {p0} ft), hanya saat pompa hidup dan bit di dasar.", { p0: n(d.pwd_offset_ft, 0) })}
      </p>}
    </div>
  );
}

/** Ringkasan look-ahead di atas grafik: merah = P90 ≥ FG, kuning = P90 ≥ FG − margin, hijau = aman sepanjang ramalan. */
function LookBanner({ la }: { la: any }) {
  if (la.empty) return <p className="muted small" style={{ margin: "6px 0" }}>{t("Ramalan otomatis belum tersedia")}{la.reason ? `: ${la.reason}` : ""}.</p>;
  const h = la.touch || la.near;
  const [bg, fg] = la.touch ? ["#FDECEC", C.fg] : la.near ? ["#FFF6DB", "#9A6700"] : ["#E8F5EC", "#1E7A45"];
  const par = t("parameter 1 jam terakhir: flow {p0} gpm · ROP {p1} ft/jam · RPM {p2} · MW {p3}", { p0: n(la.flow, 0), p1: n(la.rop, 0), p2: n(la.rpm, 0), p3: n(la.mw, 2) });
  return (
    <div className="small" style={{ background: bg, color: fg, borderRadius: 6, padding: "6px 10px", margin: "6px 0", fontWeight: 600 }}>
      {h ? (la.touch ? t("Ramalan {p0} jam: ECD P90 menyentuh FG {p1} di {p2} ft, ±{p3} jam lagi ({p4} ft di depan bit).", { p0: n(la.hours, 0), p1: n(h.fg, 2), p2: ft(h.md), p3: n(h.hours, 1), p4: ft(h.dist_ft) })
        : t("Ramalan {p0} jam: ECD P90 {p1} masuk batas FG {p2} − {p3} di {p4} ft, ±{p5} jam lagi ({p6} ft di depan bit).", { p0: n(la.hours, 0), p1: n(h.p90, 2), p2: n(h.fg, 2), p3: n(la.margin, 2), p4: ft(h.md), p5: n(h.hours, 1), p6: ft(h.dist_ft) }))
        : t("Ramalan {p0} jam ({p1} → {p2} ft): ECD P90 tetap di bawah FG − {p3}.", { p0: n(la.hours, 0), p1: ft(la.start_md), p2: ft(la.end_md), p3: n(la.margin, 2) })}
      {la.below ? <> {t("ECD P10 di bawah batas bawah di {p0} ft.", { p0: ft(la.below.md) })}</> : null}
      <div style={{ fontWeight: 400, color: "#5B6775", marginTop: 2 }}>{par}</div>
    </div>
  );
}

/** Klien 26 Des — koridor steering: flow maksimum supaya ECD P90 sepanjang ramalan ≤ FG min − margin, untuk MW sekarang
 *  dan skenario sloughing (MW + 0,2), dibandingkan dengan flow minimum lubang (klien 27 Des: ≥ 12-1/4" 600 gpm, lubang
 *  kecil 400–450 gpm; kick-off surface ±400 gpm tidak diberi aturan khusus — FG dangkal jauh di atas ECD). */
function Corridor({ co }: { co: any }) {
  if (co.empty) return <p className="muted small" style={{ margin: "4px 0" }}>{t("Koridor steering belum tersedia")}{co.reason ? `: ${co.reason}` : ""}.</p>;
  const tone = (s: any) => (s.max_flow == null || s.max_flow < co.flow_min ? ["#FDECEC", C.fg] : s.max_flow < co.flow_min_hi + 50 || !s.now_ok ? ["#FFF6DB", "#9A6700"] : ["#E8F5EC", "#1E7A45"]);
  const verdict = (s: any) => {
    if (s.max_flow == null) return t("tidak ada flow ≥ {p0} gpm yang aman: turunkan ROP / MW", { p0: n(co.grid[0], 0) });
    if (s.max_flow < co.flow_min) return t("di bawah flow minimum {p0} gpm: hole cleaning tidak cukup, turunkan ROP / MW", { p0: n(co.flow_min, 0) });
    if (s.max_flow < co.flow_min_hi) return t("di rentang flow minimum {p0}–{p1} gpm: koridor sempit", { p0: n(co.flow_min, 0), p1: n(co.flow_min_hi, 0) });
    if (s.max_flow < co.flow_min_hi + 50) return t("hanya {p0} gpm di atas flow minimum: koridor sempit", { p0: n(s.max_flow - co.flow_min_hi, 0) });
    if (!s.now_ok) return t("turunkan flow ke ≤ {p0} gpm", { p0: n(s.max_flow, 0) });
    return t("aman");
  };
  return (
    <div style={{ margin: "4px 0 6px" }}>
      <div className="small" style={{ fontWeight: 600, color: "#3A4552" }}>
        {t("Koridor steering: ECD P90 ≤ FG min − {p0} ppg sepanjang ramalan", { p0: n(co.margin, 2) })}
        {" · "}{co.flow_min === co.flow_min_hi ? t("flow minimum {p0} gpm", { p0: n(co.flow_min, 0) }) : t("flow minimum {p0}–{p1} gpm", { p0: n(co.flow_min, 0), p1: n(co.flow_min_hi, 0) })}
        {co.hole_size ? ` (${t("lubang {p0}\"", { p0: n(co.hole_size, 2) })})` : ""}
      </div>
      <table className="small" style={{ marginTop: 4 }}>
        <thead><tr><th>{t("Skenario")}</th><th>MW</th><th>{t("Flow maks aman")}</th><th>{t("Pada flow sekarang ({p0} gpm)", { p0: n(co.flow_now, 0) })}</th><th>{t("Titik terketat")}</th><th>{t("Status")}</th></tr></thead>
        <tbody>{co.scenarios.map((s: any, i: number) => {
          const [bg, fg] = tone(s);
          return (
            <tr key={i}>
              <td>{s.dmw ? t("Sloughing: MW +{p0}", { p0: n(s.dmw, 1) }) : t("MW sekarang")}</td>
              <td className="mono">{n(s.mw, 2)}</td>
              <td className="mono" style={{ fontWeight: 700 }}>{s.max_flow == null ? "—" : `${s.capped ? "≥ " : ""}${n(s.max_flow, 0)} gpm`}</td>
              <td className="mono">{s.now_p90 == null ? "—" : t("P90 {p0} · sisa {p1}", { p0: n(s.now_p90, 2), p1: n(s.now_slack, 2) })}</td>
              <td className="mono">{s.limit_md == null ? "—" : t("{p0} ft · FG {p1}", { p0: ft(s.limit_md), p1: n(s.limit_fg, 2) })}</td>
              <td style={{ background: bg, color: fg, fontWeight: 600 }}>{verdict(s)}</td>
            </tr>
          );
        })}</tbody>
      </table>
      <div className="muted small" style={{ marginTop: 2 }}>{t("Flow dicari per {p0} gpm ({p1}–{p2}); ROP, RPM ditahan seperti 1 jam terakhir. Sisa = FG − margin − P90 (ppg).", { p0: n(co.grid[2], 0), p1: n(co.grid[0], 0), p2: n(co.grid[1], 0) })}</div>
    </div>
  );
}
