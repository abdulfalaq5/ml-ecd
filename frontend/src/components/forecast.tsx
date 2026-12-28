import { useMemo, useState } from "react";
import { C, ft, LEVEL_COLOR, n, wib } from "../lib/fmt";
import { t } from "../lib/i18n";
import { AX, EChart, TIP } from "./ui";

/** Tampilan hasil ECD Forecast: mud weight window, angka awal → akhir, ringkasan teks (klien 10 & 12 Des). Dipakai halaman & laporan. */
const SAFE = "#1E9E5A";
const marginColor = (v: number | null | undefined) => (v == null ? undefined : LEVEL_COLOR[v <= 0 ? "CRITICAL" : v <= 0.25 ? "WARNING" : v <= 0.5 ? "ADVISORY" : "NORMAL"]);

/** Area terisi di antara dua deret titik (tooltip menyaring nama berawalan "_"). */
export function area(name: string, edges: [number[], number[]][][], color: string, opacity: number, o: any = {}) {
  return { name, type: "custom", silent: true, clip: true, z: 0, data: edges.map((_, i) => [edges[i][0][0][0], edges[i][0][0][1]]), itemStyle: { color },
    renderItem: (p: any, api: any) => {
      const e = edges[p.dataIndex]; if (!e) return null;
      return { type: "polygon", shape: { points: [...e.map((x) => api.coord(x[0])), ...[...e].reverse().map((x) => api.coord(x[1]))] }, style: { fill: color, opacity } };
    }, ...o };
}
/** potong menjadi ruas yang lengkap: f(i) = [titik a, titik b] atau null */
export function runs(len: number, f: (i: number) => [number[], number[]] | null) {
  const out: [number[], number[]][][] = []; let cur: [number[], number[]][] = [];
  for (let i = 0; i < len; i++) { const x = f(i); if (x) cur.push(x); else { if (cur.length > 1) out.push(cur); cur = []; } }
  if (cur.length > 1) out.push(cur);
  return out;
}
export const tipRows = (ps: any[], head: string) =>
  `<b>${head}</b>` + ps.filter((p) => !String(p.seriesName).startsWith("_") && p.value?.[1] != null)
    .map((p) => `<br/>${p.marker}${p.seriesName}: <b>${Number(p.value[1]).toFixed(2)}</b>`).join("");

/** Mud weight window per kedalaman: area aman di antara max(PP, SFG) dan FG, MW dan ECD (P10–P90) di dalamnya. */
export function WindowChart({ profile: p, timeline: tl, window: w, history: h, actual: ac, offset = 0, height = 520, pwd, tCut, fgAhead }: { profile: any; timeline: any; window: any; history?: any; actual?: any; offset?: number; height?: number; pwd?: any; tCut?: string; fgAhead?: any }) {
  const opt = useMemo(() => {
    const N = p.md.length;
    const low = p.md.map((_: number, i: number) => { const v = [p.pp[i], p.sfg[i]].filter((x) => x != null); return v.length ? Math.max(...v) : null; });
    const a = w.start, b = w.end;
    const cased = w.in_casing;
    // skala mengikuti batas yang berlaku (max PP/SFG), bukan SFG terkecil yang bisa turun sampai 0
    const own = cased ? [a.mw, b.mw] : [a.mw, b.mw, a.ecd_p10, b.ecd_p10, a.ecd_p90, b.ecd_p90];
    const lo = Math.floor(Math.min(...[...low, ...own].filter((v) => v != null)) - 0.4), hi = Math.ceil(Math.max(...[...p.fg_min, ...low, ...own].filter((v) => v != null)) + 0.2);
    const y0 = p.md[0], y1 = p.md[N - 1];
    const col = (arr: any[]) => p.md.map((m: number, i: number) => [arr[i], m]);
    const T = tl.t.map((_: string, i: number) => i).filter((i: number) => !cased && tl.bit_depth[i] >= y0 && (tl.ecd_line ?? tl.ecd_circ_all)[i] != null);
    const moving = b.md - a.md > 5;
    // ECD aktual (PWD) sebelum jam mulai, hanya saat bit di dasar: titik saat tripping bukan ECD kedalaman itu
    // digambar di kedalaman sensor PWD (bit − offset), bukan di bit: ECD terukur adalah bacaan di sensor (klien 17 Des)
    const pts = (x: any) => (cased || !x?.ecd_ok ? [] : x.ecd_ok.flatMap((v: any, i: number) => (v != null && v > lo && x.bit_depth[i] - offset >= y0 && x.hole_depth[i] - x.bit_depth[i] < 30 && (x.flow_in?.[i] ?? 0) > 50 ? [[v, x.bit_depth[i] - offset]] : [])));
    const act: number[][] = pts(h), aft: number[][] = pts(ac);
    // klien 20 Des: PWD sepanjang section sebagai garis median per 10 ft + pita P10–P90 (titik per 30 dtk menumpuk "ngruwel")
    const pw = !cased && pwd?.md?.length ? pwd : null;
    const PN = pw ? pw.md.length : 0;
    const pwLine = pw ? pw.md.flatMap((m: number, i: number) => (i > 0 && m - pw.md[i - 1] > pw.bin_ft * 3 ? [[null, null], [pw.med[i], m]] : [[pw.med[i], m]])) : [];
    const PWN = t("ECD aktual (PWD)");
    const ln = (name: string, data: any[], color: string, width = 2, type = "solid", o: any = {}) => ({ name, type: "line", data, showSymbol: false, lineStyle: { color, width, type }, itemStyle: { color }, ...o });
    const tag = (x: number, y: number, text: string, color: string, position: string) => ({ value: [x, y], symbolSize: 11, itemStyle: { color, borderColor: "#fff", borderWidth: 2 },
      label: { show: true, formatter: text, position, color: "#fff", backgroundColor: color, padding: [3, 6], borderRadius: 4, fontSize: 11, fontWeight: 600 } });
    return {
      animation: false, grid: { left: 58, right: 20, top: 78, bottom: 44 },
      legend: { top: 0, left: 0, right: 70, textStyle: { fontSize: 11 }, data: [t("Window aman"), "PP", "SFG", "FG", "MW", ...(pw ? [PWN] : act.length ? [t("ECD aktual (PWD)")] : []), ...(aft.length ? [t("ECD aktual sesudah jam mulai")] : []), ...(cased ? [] : [t("ECD ⓥ ramalan"), "ECD P10–P90"])] },
      tooltip: { ...TIP, trigger: "axis", axisPointer: { type: "line", axis: "y" }, formatter: (ps: any[]) => {
        const i = Math.max(0, Math.min(N - 1, Math.round(((ps[0]?.axisValue ?? y0) - y0) / (y1 - y0) * (N - 1))));
        const r = (l: string, v: any, c: string) => (v == null ? "" : `<br/><span style="color:${c}">●</span> ${l}: <b>${n(v)}</b>`);
        return `<b>${ft(p.md[i])} ft MD</b>${r("FG", p.fg_min[i], C.fg)}${r("SFG", p.sfg[i], C.sfg)}${r("PP", p.pp[i], C.pp)}`
          + (low[i] != null && p.fg_min[i] != null ? `<br/>${t("lebar window")}: <b>${n(p.fg_min[i] - low[i])}</b> ppg` : ""); } },
      xAxis: { type: "value", min: lo, max: hi, interval: hi - lo > 10 ? 2 : 1, name: t("Densitas ekuivalen (ppg)"), nameLocation: "middle", nameGap: 26, ...AX },
      yAxis: { type: "value", inverse: true, min: Math.floor(y0), max: Math.ceil(y1), name: t("MD ft"), nameLocation: "start", ...AX },
      series: [
        area("_low", runs(N, (i) => (low[i] == null ? null : [[lo, p.md[i]], [low[i], p.md[i]]])), C.pp, 0.07),
        area("_loss", runs(N, (i) => (p.fg_min[i] == null ? null : [[p.fg_min[i], p.md[i]], [hi, p.md[i]]])), C.fg, 0.08),
        area(t("Window aman"), runs(N, (i) => (low[i] == null || p.fg_min[i] == null || low[i] >= p.fg_min[i] ? null : [[low[i], p.md[i]], [p.fg_min[i], p.md[i]]])), SAFE, 0.2),
        ln("PP", col(p.pp), C.pp), ln("SFG", col(p.sfg), C.sfg, 2, "dashed"), ln("FG", col(p.fg_min), C.fg, 2.4, "solid", {
          markLine: { symbol: "none", silent: true, label: { position: "insideStartBottom", fontSize: 10, color: C.muted }, lineStyle: { color: "#7A8694", type: "dotted" }, data: [
            ...(p.shoe_md && p.shoe_md >= y0 ? [{ yAxis: p.shoe_md, label: { formatter: t("shoe {p0} ft", { p0: ft(p.shoe_md) }) } }] : []),
            ...(cased || a.md < y0 ? [] : [{ yAxis: a.md, label: { position: "insideStartTop", formatter: t("bit awal {p0} ft", { p0: ft(a.md) }) } }]), ...(moving && !cased ? [{ yAxis: b.md, label: { formatter: t("bit akhir {p0} ft", { p0: ft(b.md) }) } }] : [])] } }),
        // satu kedalaman (sirkulasi / diam): pita digambar setipis pita kedalaman kecil supaya tetap terlihat
        ...(cased ? [] : [area("ECD P10–P90", moving ? runs(T.length, (k) => { const i = T[k]; return [[tl.ecd_p10[i], tl.bit_depth[i]], [tl.ecd_p90[i], tl.bit_depth[i]]]; })
          : [[[[b.ecd_p10, b.md - (y1 - y0) * 0.008], [b.ecd_p90, b.md - (y1 - y0) * 0.008]], [[b.ecd_p10, b.md + (y1 - y0) * 0.008], [b.ecd_p90, b.md + (y1 - y0) * 0.008]]]], C.ecd, 0.3, { z: 3 })]),
        ln("MW", cased ? [[b.mw, y0], [b.mw, y1]] : [[a.mw, y0], ...(a.md >= y0 ? [[a.mw, a.md]] : []), ...T.map((i: number) => [tl.mw[i], tl.bit_depth[i]])], C.mw, 2.6, "solid", { z: 4 }),
        ...(cased ? [] : [ln(t("ECD ⓥ ramalan"), T.map((i: number) => [(tl.ecd_line ?? tl.ecd_circ_all)[i], tl.bit_depth[i]]), C.ecd, 3.2, "solid", { z: 5 })]),
        ...(pw ? [
          area(PWN, runs(PN, (i) => (i > 0 && pw.md[i] - pw.md[i - 1] > pw.bin_ft * 3 ? null : [[pw.p10[i], pw.md[i]], [pw.p90[i], pw.md[i]]])), "#1B2430", 0.14, { z: 4 }),
          ...(act.length ? [{ name: "_raw", type: "scatter", data: act, symbolSize: 3, itemStyle: { color: "#1B2430", opacity: 0.22 }, z: 4, silent: true }] : []),
          ln(PWN, pwLine, "#1B2430", 2.8, "solid", { z: 6, connectNulls: false }),
          { name: "_pwdlast", type: "scatter", z: 7, silent: true, data: [{ ...tag(pw.last.ecd, pw.last.md, t("PWD terakhir {p0} · sensor {p1} ft (bit {p2}) · {p3}", { p0: n(pw.last.ecd), p1: ft(pw.last.md), p2: ft(pw.last.bit), p3: wib(pw.last.t) }), "#1B2430", "right") }] },
        ] : act.length ? [{ name: t("ECD aktual (PWD)"), type: "scatter", data: act, symbolSize: 5, itemStyle: { color: "#1B2430" }, z: 5, silent: true }] : []),
        ...(aft.length ? [{ name: t("ECD aktual sesudah jam mulai"), type: "scatter", data: aft, symbolSize: 5, itemStyle: { color: "#C2185B" }, z: 6, silent: true }] : []),
        ...(fgAhead && fgAhead.md <= y1 ? [{ name: "_fgahead", type: "scatter", z: 8, symbol: "triangle", symbolRotate: 90, silent: true, data: [{ value: [fgAhead.fg, fgAhead.md], symbolSize: 12, itemStyle: { color: C.fg },
          label: { show: true, position: "left", formatter: t("FG min {p0} @ {p1} ft", { p0: n(fgAhead.fg), p1: ft(fgAhead.md) }), fontSize: 11, fontWeight: 600, color: C.fg,
            // klien 26 Des: label tertutup tag MW / ECD ⓥ di bit akhir → geser satu baris (ke bawah bila ada ruang, selain itu ke atas)
            ...(Math.abs(fgAhead.md - b.md) < (y1 - y0) * 0.04 ? { offset: [0, y1 - b.md > (y1 - y0) * 0.03 ? 20 : -20], backgroundColor: "#FFFFFFE6", padding: [1, 4], borderRadius: 3 } : {}) } }] }] : []),
        { name: "_tag", type: "scatter", z: 6, data: cased ? [tag(b.mw, (y0 + y1) / 2, `${t("MW statis")} ${n(b.mw)}`, C.mw, "left")] : [tag(b.ecd, b.md, `ECD ⓥ ${n(b.ecd)}`, C.ecd, "right"), tag(b.mw, b.md, `MW ${n(b.mw)}`, C.mw, "left")] },
      ],
    };
  }, [p, tl, w, h, ac, offset, pwd, fgAhead]);
  // celah antara PWD terakhir (kedalaman sensor) dan bit di jam mulai: offset sensor + PWD yang belum ter-upload
  const gap = !w.in_casing && pwd?.last && w.start?.md != null ? w.start.md - pwd.last.md : null;
  const late = pwd?.last && tCut ? (new Date(tCut).getTime() - new Date(pwd.last.t).getTime()) / 60000 : 0;
  return (<>
    {w.in_casing && <p className="note" style={{ marginTop: 0 }}>{t("Bit masih di dalam casing (shoe {p0} ft): yang berlaku di open hole adalah MW statis, jadi ECD di bit tidak digambar di window.", { p0: ft(w.shoe_md) })}</p>}
    {offset > 0 && <p className="note" style={{ marginTop: 0 }}>{t("ECD aktual digambar di kedalaman sensor PWD: bit − {p0} ft.", { p0: n(offset, 0) })}
      {pwd?.md?.length ? <> {t("Garis = median per {p0} ft sepanjang section, pita = P10–P90.", { p0: pwd.bin_ft })}</> : null}
      {fgAhead ? <> {t("FG min di depan bit akhir rencana: {p0} ppg @ {p1} ft ({p2} ft lagi).", { p0: n(fgAhead.fg), p1: ft(fgAhead.md), p2: ft(fgAhead.dist) })}</> : null}
      {gap != null && gap > 20 && <> {t("Celah {p0} ft antara PWD terakhir ({p1} ft, {p2}) dan bit di jam mulai ({p3} ft): sensor {p4} ft di atas bit", { p0: ft(gap), p1: ft(pwd.last.md), p2: wib(pwd.last.t), p3: ft(w.start.md), p4: n(offset, 0) })}{late > 15 ? t("; PWD sesudah {p0} belum ter-upload", { p0: wib(pwd.last.t) }) : ""}.</>}</p>}
    {w.shoe_md == null && <p className="note" style={{ marginTop: 0 }}>{t("Shoe belum diisi atau lebih dalam dari lubang saat ini: batas open hole di atas bit belum diperhitungkan.")}</p>}
    <EChart option={opt} height={height} /></>);
}

function Tile({ l, a, b, u, d = 2, color, s }: { l: string; a: any; b: any; u: string; d?: number; color?: string; s?: string }) {
  return (
    <div className="fc-tile" style={{ borderLeftColor: color || "#D5DCE4" }}>
      <div className="l">{l}</div>
      <div className="v"><span>{a == null ? "—" : n(a, d)}</span><i>→</i><b style={{ color }}>{b == null ? "—" : n(b, d)}</b> <small>{u}</small></div>
      {s && <div className="s">{s}</div>}
    </div>
  );
}

/** Angka awal → akhir rencana: hidraulika dan pressure window. */
export function ForecastNumbers({ w, spp, last }: { w: any; spp?: any; last?: any }) {
  const a = w.start, b = w.end;
  return (
    <div>
      <h3 style={{ marginTop: 0 }}>{t("Hidraulika, awal → akhir rencana")}</h3>
      <div className="fc-tiles">
        <Tile l="MW" a={a.mw} b={b.mw} u="ppg" color={C.mw} />
        <Tile l={t("ECD ⓥ ramalan")} a={a.ecd} b={b.ecd} u="ppg" color={C.ecd} s={t("P10–P90 akhir: {p0}–{p1}", { p0: n(b.ecd_p10), p1: n(b.ecd_p90) }) + (last ? " · " + t("aktual terakhir {p0}", { p0: n(last.ppg) }) : "")} />
        <Tile l="ECD − MW" a={a.apl} b={b.apl} u="ppg" />
        <Tile l={t("Tekanan hidrostatik")} a={a.hydrostatic_psi} b={b.hydrostatic_psi} u="psi" d={0} />
        <Tile l="Annular pressure loss" a={a.apl_psi} b={b.apl_psi} u="psi" d={0} />
        <Tile l={t("BHCP (tekanan dasar lubang saat sirkulasi)")} a={a.bhcp_psi} b={b.bhcp_psi} u="psi" d={0} s={t("gradien {p0} psi/ft", { p0: n(b.gradient_psi_ft, 3) })} />
      </div>
      <h3>{t("Pressure window")}</h3>
      {b.fg == null && b.lower_oh == null ? <p className="note">{t("Margin tidak dihitung: PPFG tidak dipilih atau belum ada.")}</p> : (
        <div className="fc-tiles">
          <Tile l={t("Margin FG − ECD")} a={a.m_fg} b={b.m_fg} u="ppg" color={marginColor(b.m_fg)} s={(b.fg_at === "hole" ? t("FG dasar lubang {p0} @ {p1} ft (bit di casing)", { p0: n(b.fg), p1: ft(b.fg_md_at) }) : t("FG bit {p0}", { p0: n(b.fg) }))
            + " · " + t("pada P90: {p0}", { p0: n(b.m_fg_p90) })
            + (b.fg_oh != null && b.fg_oh_md != null && b.fg != null && b.fg_oh < b.fg - 0.005 ? " · " + t("info: FG terendah open hole {p0} @ {p1} ft (sudah terlewati, tidak masuk margin)", { p0: n(b.fg_oh), p1: ft(b.fg_oh_md) }) : "")} />
          {!w.in_casing && <><Tile l={t("Margin ECD − SFG")} a={a.m_sfg} b={b.m_sfg} u="ppg" color={marginColor(b.m_sfg)} s={`SFG ${n(b.sfg)}`} />
          <Tile l={t("Margin ECD − PP")} a={a.m_pp} b={b.m_pp} u="ppg" color={marginColor(b.m_pp)} s={`PP ${n(b.pp)}`} /></>}
          <Tile l={t("Margin statis (pompa mati)")} a={a.m_static} b={b.m_static} u="ppg" color={marginColor(b.m_static)} s={b.lower_oh_md != null && Math.abs(b.lower_oh_md - b.md) > 1 ? t("MW {p0} − batas bawah di dasar lubang {p1} @ {p2} ft (bit di dalam casing)", { p0: n(b.mw), p1: n(b.lower_oh), p2: ft(b.lower_oh_md) }) : t("MW − batas bawah di kedalaman bit {p0}", { p0: n(b.lower_oh) })} />
        </div>)}
      <p className="note">{t("Tekanan = 0,052 × ppg × TVD survey ({p0} → {p1} ft).", { p0: ft(a.tvd), p1: ft(b.tvd) })}{" "}
        {spp && t("SPP aktual terakhir {p0} psi pada {p1} gpm ({p2}); SPP belum diramalkan.", { p0: n(spp.psi, 0), p1: n(spp.flow, 0), p2: wib(spp.t, true) })}{" "}
        {t("P10–P90 empiris dari uji mundur {p0} ramalan di {p1} sumur: ±{p2}% ECD terukur masuk rentang, bila rencana dijalankan.", { p0: w.band.cuts, p1: w.band.wells, p2: w.band.coverage })}</p>
    </div>
  );
}

/** Teks siap kirim WhatsApp. f = {well, window, summary, reference, model, ppfg, spp_last}. */
export function forecastText(f: any): string {
  const { start: a, end: b, band } = f.window, s = f.summary, ref = f.reference || {};
  const ar = (x: any, y: any, u: string, d = 2) => `${x == null ? "—" : n(x, d)} → ${y == null ? "—" : n(y, d)} ${u}`;
  const has = b.fg != null || b.lower_oh != null, cased = f.window.in_casing;
  const L: string[] = [`*ML ECD Forecast – ${f.well || "—"} | ${f.model || "—"}*`, `${ft(a.md)} → ${ft(b.md)} ft MD · ${wib(s.start, true)} → ${wib(s.end, true)}`, "",
    `*${t("Hidraulika (awal → akhir)")}*`, `• MW: ${ar(a.mw, b.mw, "ppg")}`, ...(f.ecd_last ? [`• ${t("ECD aktual terakhir: {p0} ppg @ {p1} ft ({p2})", { p0: n(f.ecd_last.ppg), p1: ft(f.ecd_last.md), p2: wib(f.ecd_last.t, true) })}`] : []),
    `• ${t("ECD ⓥ (virtual / ramalan)")}: ${ar(a.ecd, b.ecd, "ppg")} (P10–P90 ${n(b.ecd_p10)}–${n(b.ecd_p90)})`, `• ECD − MW: ${ar(a.apl, b.apl, "ppg")}`,
    `• ${t("Tekanan hidrostatik")}: ${ar(a.hydrostatic_psi, b.hydrostatic_psi, "psi", 0)}`, `• Annular pressure loss: ${ar(a.apl_psi, b.apl_psi, "psi", 0)}`, `• BHCP (Bottom Hole Circulating Pressure): ${ar(a.bhcp_psi, b.bhcp_psi, "psi", 0)}`];
  if (f.spp_last) L.push(`• ${t("SPP aktual terakhir: {p0} psi @ {p1} gpm", { p0: n(f.spp_last.psi, 0), p1: n(f.spp_last.flow, 0) })}`);
  if (has) {
    L.push("", `*${t("Pressure window (awal → akhir)")}*`, ...(cased ? [] : [`• PP: ${ar(a.pp, b.pp, "ppg")}`, `• SFG: ${ar(a.sfg, b.sfg, "ppg")}`]), `• FG min: ${ar(a.fg, b.fg, "ppg")}`,
      ...(cased ? [`• ${t("Batas bawah open hole")}: ${ar(a.lower_oh, b.lower_oh, "ppg")}`] : [`• ${t("Margin ECD − PP")}: ${ar(a.m_pp, b.m_pp, "ppg")}`, `• ${t("Margin ECD − SFG")}: ${ar(a.m_sfg, b.m_sfg, "ppg")}`]), `• ${t("Margin FG − ECD")}: ${ar(a.m_fg, b.m_fg, "ppg")}`, `• ${t("Margin statis (pompa mati)")}: ${ar(a.m_static, b.m_static, "ppg")}`);
    if (f.ppfg && f.ppfg.status !== "approved") L.push(`_${t("PPFG v{p0} belum approved: margin hanya untuk uji coba.", { p0: f.ppfg.version })}_`);
  }
  const O: string[] = [], R: string[] = [];
  const dE = b.ecd - a.ecd, dA = b.apl - a.apl;
  O.push(Math.abs(dE) < 0.05 ? t("ECD diperkirakan stabil di ±{p0} ppg.", { p0: n(b.ecd) }) : dE > 0 ? t("ECD diperkirakan naik {p0} ppg sampai akhir rencana.", { p0: n(dE) }) : t("ECD diperkirakan turun {p0} ppg sampai akhir rencana.", { p0: n(-dE) }));
  if (Math.abs(dA) >= 0.05) O.push(dA > 0 ? t("ECD − MW naik {p0} ppg: kontribusi gesekan annulus dan cutting bertambah.", { p0: n(dA) }) : t("ECD − MW turun {p0} ppg: kontribusi gesekan annulus dan cutting berkurang.", { p0: n(-dA) }));
  if (cased) O.push(t("Bit di dalam casing (shoe {p0} ft): margin dihitung untuk open hole di bawah shoe dengan MW statis.", { p0: ft(f.window.shoe_md) }));
  const mg = s.margin_min;
  if (has && mg) O.push((mg.at_md != null ? t("Margin terkecil {p0} ppg ke {p1} di {p2} ft, saat bit {p3} ft ({p4}).", { p0: n(mg.margin), p1: t(mg.kind), p2: ft(mg.at_md), p3: ft(mg.md), p4: wib(mg.time) })
    : t("Margin terkecil {p0} ppg ke {p1}, di {p2} ft ({p3}).", { p0: n(mg.margin), p1: t(mg.kind), p2: ft(mg.md), p3: wib(mg.time) })));
  if (has && b.m_fg != null && b.m_fg > 0 && b.m_fg_p90 <= 0) O.push(t("Batas atas ramalan (P90) melewati FG di akhir rencana."));
  if (has && b.m_static != null && b.m_static < 0) O.push(t("MW statis {p0} ppg di bawah batas bawah di kedalaman bit: saat pompa mati lubang tidak tertahan penuh.", { p0: n(-b.m_static) }));
  O.push(ref.n_calib > 0 ? t("Dikoreksi dengan {p0} titik ECD terukur terakhir (bias {p1} ppg).", { p0: ref.n_calib, p1: n(ref.bias) }) : t("Tidak ada ECD terukur untuk koreksi: ramalan hanya dari model."));
  if (has && b.m_fg != null && b.m_fg_p90 <= 0.25) R.push(t("Siapkan langkah untuk loss: pantau flow out dan pit, naikkan pompa bertahap setelah sambung pipa."));
  if (has && b.m_static != null && b.m_static < 0.25) R.push(t("Tinjau MW terhadap PP / SFG bersama Geomechanics sebelum pompa dimatikan lama."));
  R.push(t("Pantau ECD aktual terhadap rentang P10–P90 dan SPP terhadap nilai terakhir."));
  if (dA >= 0.05) R.push(t("Jaga hole cleaning: evaluasi flow, RPM, dan ROP dalam batas operasi."));
  R.push(t("Surge / swab belum dihitung: batasi kecepatan pipa di open hole."), t("Hitung ulang ramalan bila rencana, MW, atau flow berubah, atau ada data PWD baru."));
  const num = (x: string[]) => x.map((v, i) => `${i + 1}. ${v}`);
  L.push("", `*${t("Observasi")}*`, ...num(O), "", `*${t("Rekomendasi RTO")}*`, ...num(R), "", `_${t("P10–P90 empiris dari {p0} uji mundur; perlu diverifikasi engineer.", { p0: band.cuts })}_`);
  return L.join("\n");
}

export function ForecastText({ f }: { f: any }) {
  const text = useMemo(() => forecastText(f), [f]);
  const [done, setDone] = useState<"" | "ok" | "fail">("");
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setDone("ok"); }
    catch {                       // http tanpa TLS: clipboard API tidak tersedia
      const a = document.createElement("textarea"); a.value = text; document.body.appendChild(a); a.select();
      const ok = document.execCommand("copy"); a.remove(); setDone(ok ? "ok" : "fail");
    }
    setTimeout(() => setDone(""), 3000);
  };
  return (
    <div>
      <div className="row"><h3 style={{ margin: 0 }}>{t("Ringkasan siap kirim")}</h3><span className="sp" /><button className="pri" onClick={copy}>{done === "ok" ? t("Tersalin ✓") : done === "fail" ? t("Gagal, salin manual") : t("Salin untuk WhatsApp")}</button></div>
      <pre className="fc-text">{text}</pre>
    </div>
  );
}
