import { useMemo } from "react";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { C, RATHOLE, ft, n, wib } from "../lib/fmt";
import { AX, EChart, Err, TIP, WellSelect } from "../components/ui";
import { t } from "../lib/i18n";

export default function ProfilDepth() {
  const { wellId } = useApp();
  const { data, err } = useFetch<any>(() => (wellId ? api.get(`/wells/${wellId}/profile`) : null), [wellId]);
  const option = useMemo(() => {
    if (!data) return null;
    const pp = data.pp || {};
    const line = (name: string, xs: any[], ys: any[], color: string, dash = false, w = 1.6) => ({ type: "line", name, data: (xs || []).map((x: any, i: number) => [x, ys[i]]), showSymbol: false, lineStyle: { color, width: w, type: dash ? "dashed" : "solid" }, itemStyle: { color } });
    const series: any[] = [];
    if (pp.md) {
      series.push(line("PP", pp.pp, pp.md, C.pp), line("SFG", pp.sfg, pp.md, C.sfg, true), line("FG_min", pp.fg_min, pp.md, C.fg), line("FG_max", pp.fg_max, pp.md, "#B42318", true, 1));
    }
    if (data.mw?.md) series.push({ ...line(data.mw_src === "drilled" ? t("MW saat dibor") : "MW", data.mw.mw, data.mw.md, C.mw, false, 2), step: "end" });
    if (data.ecd_measured?.md) {
      // klien 26 Des: file Rec 02 depth bisa tertinggal (BEKA 0259: berhenti di shoe 21 Des) → isi dari Rec 02 berbasis waktu
      const em = data.ecd_measured, src: string[] = em.src || em.md.map(() => "d");
      const pts = (k: string) => em.md.map((m: number, i: number) => (src[i] === k ? [em.ecd[i], m] : null)).filter(Boolean);
      const d = pts("d"), tm = pts("t");
      if (d.length) series.push({ type: "scatter", name: t("ECD terukur (Rec 02 depth)"), data: d, symbolSize: 3, itemStyle: { color: C.ecd } });
      if (tm.length) series.push({ type: "scatter", name: t("ECD terukur (Rec 02 waktu)"), data: tm, symbolSize: 3, itemStyle: { color: "#B5530B" } });
    }
    if (data.rathole) series.push({ type: "line", name: t("Zona rathole"), data: [], itemStyle: { color: RATHOLE }, markArea: { silent: true, itemStyle: { color: RATHOLE + "33", borderColor: RATHOLE, borderType: "dashed", borderWidth: 1 }, label: { show: true, position: "insideTopRight", color: "#8A4B00", fontSize: 11, formatter: t("rathole {p0}–{p1} ft", { p0: ft(data.rathole.top_md), p1: ft(data.rathole.base_md) }) }, data: [[{ yAxis: data.rathole.top_md }, { yAxis: data.rathole.base_md }]] } });
    const shoes = data.shoes?.length ? data.shoes : data.shoe_md ? [{ md: data.shoe_md, label: "shoe" }] : [];
    if (shoes.length) series.push({ type: "line", name: "Shoe", data: [], markLine: { symbol: "none", data: shoes.map((x: any) => ({ yAxis: x.md, label: { formatter: `${x.label} ${ft(x.md)} ft`, color: "#5B6775" } })), lineStyle: { color: "#5B6775", type: "dotted" } } });
    return {
      backgroundColor: "transparent", animation: false, legend: { textStyle: { color: "#3A4552" }, top: 0 },
      grid: { left: 70, right: 96, top: 76, bottom: 40 }, tooltip: { ...TIP, trigger: "item" },
      xAxis: { type: "value", name: "ppg", nameLocation: "middle", nameGap: 26, scale: true, ...AX, position: "top" },
      yAxis: { type: "value", name: t("MD (ft)"), inverse: true, ...AX, nameLocation: "middle", nameGap: 50 },
      dataZoom: [{ type: "inside", yAxisIndex: 0 }, { type: "slider", yAxisIndex: 0, right: 0, width: 14, textStyle: { color: "#5B6775" } }],
      series,
    };
  }, [data]);
  return (
    <>
      <div className="top"><h1>{t("Profil Depth")}</h1><WellSelect /><span className="sp" />
        {data?.ppfg ? <span className="chip">{t("PPFG Rec 03 v")}{data.ppfg.version} · {data.ppfg.status}</span> : data && <span className="chip" style={{ color: "#E07A10" }}>{t("Belum ada PPFG approved — approve di Formasi & FG")}</span>}
      </div>
      <Err e={err} />
      {data?.ecd_sources && (data.ecd_sources.n_depth > 0 || data.ecd_sources.n_time > 0) && (
        <p className="note" style={{ margin: "0 0 8px" }}>
          {t("ECD terukur per 10 ft (spike dibuang):")}{" "}
          {data.ecd_sources.depth_max_md != null && t("Rec 02 depth s/d {p0} ft", { p0: ft(data.ecd_sources.depth_max_md) })}
          {data.ecd_sources.depth_max_md != null && data.ecd_sources.time_max_md != null && " · "}
          {data.ecd_sources.time_max_md != null && t("Rec 02 waktu (kedalaman sensor PWD) s/d {p0} ft", { p0: ft(data.ecd_sources.time_max_md) })}
          {data.ecd_sources.data_end && <>{" · "}{t("data s/d {p0}", { p0: wib(data.ecd_sources.data_end, true) })}</>}
          {data.mw_src === "drilled" && <>{" · "}{t("MW saat dibor = isian MW berbasis waktu ketika kedalaman itu ditembus (tabel MW per kedalaman kosong)")}</>}
        </p>
      )}
      {data && (
        <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1.1fr)", alignItems: "start" }}>
          <div className="card">{option && <EChart option={option} height={720} />}</div>
          <div className="grid">
            {data.mw_below?.length > 0 && (
              <div className="err">{t("MW di bawah batas bawah max(PP,SFG) pada")}{" "}{data.mw_below.length}{" "}{t("interval:")}{" "}{data.mw_below.map((r: any) => t("{p0}–{p1} ft ({p2} ppg)", { p0: ft(r.a), p1: ft(r.b), p2: n(r.low_margin) })).join(", ")}{t(". Rekomendasi verifikasi dengan Mud Eng / Geomechanics.")}</div>
            )}
            <div className="card">
              <h3>{t("Tabel interval (500 ft)")}</h3>
              <table>
                <thead><tr><th>{t("Interval MD (ft)")}</th><th>{t("PP")}</th><th>{t("SFG")}</th><th>{t("MW")}</th><th>{t("ECD terukur (med)")}</th><th>{t("FG_min")}</th><th>{t("Margin ke PP statis")}</th><th>{t("Margin ke FG")}</th><th>{t("Status")}</th></tr></thead>
                <tbody>
                  {data.intervals.length === 0 && <tr><td colSpan={9} className="muted">{t("Butuh Rec 03 (PPFG) dan MW (Rec 04 atau isian MW berbasis waktu).")}</td></tr>}
                  {data.intervals.map((r: any, i: number) => (
                    <tr key={i}><td className="mono">{ft(r.a)}–{ft(r.b)}</td><td className="mono">{n(r.pp)}</td><td className="mono">{n(r.sfg)}</td><td className="mono">{n(r.mw)}</td>
                      <td className="mono">{n(r.ecd)}</td><td className="mono">{n(r.fg_min)}</td>
                      <td className="mono" style={{ color: r.low_margin < 0 ? "#D63A40" : undefined }}>{n(r.low_margin)}</td><td className="mono">{n(r.up_margin)}</td>
                      <td className="small" style={{ color: r.low_margin < 0 ? "#D63A40" : "#5B6775" }}>{r.flag}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="note">{t("Margin ke PP statis = MW − max(PP,SFG). Margin ke FG = FG_min − ECD terukur (median interval). Semua nilai ppg EMW pada TVD datum PPFG.")}</p>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
