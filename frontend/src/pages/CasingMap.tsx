import { useEffect, useMemo, useRef, useState } from "react";
import type * as echarts from "echarts";
import { api } from "../lib/api";
import { useApp } from "../lib/ctx";
import { ft, n, wib } from "../lib/fmt";
import { AX, EChart, Err, TIP, WellSelect } from "../components/ui";
import { lang, t } from "../lib/i18n";

/** Casing Alert Map (persiapan RIH casing di lubang yang sudah dibor) — klien 9–10 Des, pengganti Studi Kasus Rathole.
 *  Alert per interval kedalaman dari data saat bor (PPFG vs MW, survey DLS, ECD terukur, ROP Navita, kejadian saat bor,
 *  overpull wiper trip, GR / caliper bila ada), masing-masing dengan rekomendasi otomatis yang bisa diedit → disimpan,
 *  diunduh sebagai PowerPoint untuk dikirim ke grup rig sebelum RIH casing. */

type Zone = { type: string; a: number; b: number; title: string; color: string; desc: string; rec: string; level: string; show?: boolean; score?: number | null };
type SchNote = { md: number; text: string; color: string };
type Notes = { tight_spot: string; mud: string; break_circ: string; sch?: SchNote[] };
const PALETTE = ["5B7A99", "8A6D3B", "7E57C2", "E53935", "1AA39A", "D9822B", "C62828"];
const LVL: Record<string, string> = { WARNING: "#D63A40", ADVISORY: "#E0A100" };
const CUT_LABEL: Record<string, string> = {
  sand_gr: "Sand: GR < (API)", shale_gr: "Shale: GR > (API)", ug_margin: "Undergauge: bit − (in)", wo_margin: "Washout: bit + (in)",
  invalid_cal: "Caliper invalid ≤ (in)", slow_rop: "Garis ROP lambat (info, ft/jam)", dp_limit: "Depleted: ΔP > (psi)",
  collapse_margin: "Collapse: SFG > MW − (ppg)", loss_margin: "Loss: FG − MW < (ppg)", ecd_fg_margin: "ECD saat bor: FG − ECD < (ppg)",
  dls_adv: "DLS ADVISORY ≥ (°/100 ft)", dls_warn: "DLS WARNING ≥ (°/100 ft)", wiper_klb: "Wiper: overpull ≥ (klb)", wiper_warn_klb: "Wiper WARNING ≥ (klb)", held_h: "Casing tertahan ≥ (jam)", held_ft: "… dalam rentang (ft)",
  spp_limit: "Batas SPP rig saat washdown (psi)", pump_fg_margin: "Jendela pompa: ECD ≤ FG min − (ppg)", pump_min_gpm: "Jendela pompa sempit: flow aman < (gpm)", pump_q1: "Profil ECD washdown pada (gpm), 1", pump_q2: "Profil ECD washdown pada (gpm), 2", pump_q3: "Profil ECD washdown pada (gpm), 3",
  hole_min_n: "Masalah lubang: min. indikasi", break_circ_ft: "Break circulation tiap (ft)",
  show_top: "Alert prioritas di peta (jumlah)", dls_smooth_ft: "Garis DLS halus: jendela (ft)",
  po_min_flow_frac: "Pack-off: abaikan bila flow < (× flow normal)", po_onbottom_pct: "Pack-off saat bor: SPP naik ≥ (%, 0 = mati)",
  surge_margin: "Surge: EMW ≤ FG − (ppg)", swab_margin: "Swab: EMW ≥ PP + (ppg)", casing_closed: "Casing float tertutup (1) / auto-fill (0)",
  kc: "Clinging constant Kc", surge_adv_fpm: "Surge ADVISORY: RIH maks < (ft/mnt)", surge_warn_fpm: "Surge WARNING: RIH maks < (ft/mnt)",
  swab_adv_fpm: "Swab ADVISORY: POOH maks < (ft/mnt)", swab_warn_fpm: "Swab WARNING: POOH maks < (ft/mnt)", joint_ft: "Panjang joint casing (ft)", stand_ft: "Panjang stand (ft)",
};
/** klien 17 Des: judul halaman / peta / PowerPoint */
export const PAGE_TITLE = "Post-Drilling Wellbore Quality & Casing Readiness Assessment";
// klien 19 Des: sebelum rangkaian bor sampai permukaan setelah TD = preliminary; sesudahnya = post POOH
export const PAGE_TITLE_PRE = "Preliminary Prior to POOH – Wellbore Quality & Casing Readiness Assessment";
export const PAGE_TITLE_POST = "Post POOH – Wellbore Quality & Casing Readiness Assessment";
const PLAN_C = "#00A651";     // warna plan (inklinasi & DLS): kontras dengan aktual biru tua / hitam
/** ISO → "YYYY-MM-DDTHH:MM" WIB untuk input datetime-local */
const toWibInput = (iso?: string | null) => (iso ? new Date(new Date(iso).getTime() + 7 * 3600e3).toISOString().slice(0, 16) : "");
const RUN_KIND: Record<string, string> = { wiper: "Wiper trip / trip BHA (dipakai)", casing: "RIH casing (dipisah)", skip: "Tidak dipakai" };
const PO_WHY: Record<string, string> = { low_flow: "pompa belum penuh", on_bottom: "tekanan motor saat bor" };
const hex = (c: string) => `#${c}`;
/** 9.625 → 9-5/8" */
export function fmtIn(x?: number | null) {
  if (!x) return "";
  const w = Math.floor(x), fr = x - w;
  for (const den of [2, 4, 8, 16]) {
    const k = Math.round(fr * den);
    if (Math.abs(fr * den - k) < 0.02) {
      if (k === 0) return `${w}"`;
      if (k === den) return `${w + 1}"`;
      let a = k, b = den; while (a % 2 === 0 && b % 2 === 0) { a /= 2; b /= 2; }
      return `${w}-${a}/${b}"`;
    }
  }
  return `${x}"`;
}

export default function CasingMap() {
  const { wellId, can } = useApp();
  const [init, setInit] = useState<any>(null);
  const [inp, setInp] = useState<any>(null);
  const [opt, setOpt] = useState<Record<string, string>>({});
  const [rtOff, setRtOff] = useState("");
  const [res, setRes] = useState<any>(null);
  const [zones, setZones] = useState<Zone[]>([]);
  const [notes, setNotes] = useState<Notes>({ tight_spot: "", mud: "", break_circ: "" });
  const [mapId, setMapId] = useState<number | null>(null);
  const [all, setAll] = useState(false);
  const [showFlt, setShowFlt] = useState(false);
  const [logo, setLogo] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const schRef = useRef<echarts.ECharts | null>(null);
  const trkRef = useRef<echarts.ECharts | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const planRef = useRef<HTMLInputElement>(null);

  const loadInit = async () => {
    if (!wellId) return;
    setErr(null);
    try {
      const d = await api.get(`/wells/${wellId}/casing-map/init`);
      setInit(d);
      return d;
    } catch (e: any) { setErr(e.message); }
  };
  useEffect(() => { api.get("/branding/logo").then((x: any) => setLogo(x?.data_url || null)).catch(() => setLogo(null)); }, []);
  useEffect(() => {
    setInit(null); setRes(null); setZones([]); setMapId(null); setTitle(""); setMsg(null);
    loadInit().then((d) => d && setInp({ ...d.defaults, log_id: d.logs[0]?.id ?? "", team: "", vs_az: "" }));
  }, [wellId]); // eslint-disable-line react-hooks/exhaustive-deps

  const analyze = async (i = inp, keep?: { zones: Zone[]; notes: Notes }) => {
    if (!wellId || !i) return;
    setBusy(t("menganalisa…")); setErr(null); setMsg(null);
    try {
      const o = Object.fromEntries(Object.entries(opt).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]));
      const d = await api.post(`/wells/${wellId}/casing-map/analyze`, {
        shoe: Number(i.shoe), td: Number(i.td), bit: Number(i.bit), mw: i.mw === "" || i.mw == null ? null : Number(i.mw),
        log_id: i.log_id ? Number(i.log_id) : null, vs_az: i.vs_az === "" || i.vs_az == null ? null : Number(i.vs_az), opt: o, lang,
        t_start: i.t_start ? `${i.t_start}:00+07:00` : null, t_end: i.t_end ? `${i.t_end}:00+07:00` : null, run_kinds: i.run_kinds || null,
        casing: i.casing || null, casing_tally: i.casing_tally || null,
      });
      setRes(d);
      setZones(keep ? keep.zones.map((z: any) => ({ level: "ADVISORY", ...z, show: z.show !== false })) : d.zones.map((z: any) => ({ type: z.type, a: z.a, b: z.b, title: z.title, color: z.color, desc: z.desc, rec: z.rec, level: z.level, show: z.show !== false, score: z.score })));
      // catatan skema pengguna (klien 20 Des) tetap dipertahankan saat analisa ulang
      setNotes((prev) => (keep ? keep.notes : { tight_spot: d.suggest.tight_spot, mud: d.suggest.mud, break_circ: d.suggest.break_circ, sch: prev.sch }));
    } catch (e: any) { setErr(e.message); }
    setBusy("");
  };

  const upload = async (fl: FileList | null) => {
    if (!fl?.length || !wellId) return;
    const fd = new FormData(); fd.append("file", fl[0]); fd.append("offset_ft", rtOff);
    setBusy(t("membaca log…")); setErr(null);
    try { const x = await api.form(`/wells/${wellId}/oh-logs`, fd); await loadInit(); setInp({ ...inp, log_id: x.id }); setMsg(t("Log {p0} terbaca: GR {p1}, caliper {p2}, resistivity {p5}, {p3}–{p4} ft.", { p0: x.filename, p1: x.gr_curve ?? "—", p2: x.cal_curve ?? "—", p5: x.res_curve ?? "—", p3: ft(x.md_min), p4: ft(x.md_max) }) + (x.offset_ft != null ? " " + t("Log realtime (Rec 08): kedalaman = bit depth saat bor − offset sensor {p0} ft.", { p0: x.offset_ft }) : "")); }
    catch (e: any) { setErr(e.message); }
    setBusy(""); if (fileRef.current) fileRef.current.value = "";
  };
  const uploadPlan = async (fl: FileList | null) => {
    if (!fl?.length || !wellId) return;
    const fd = new FormData(); fd.append("file", fl[0]);
    setBusy(t("membaca wellplan…")); setErr(null);
    try { const x = await api.form(`/wells/${wellId}/well-plan`, fd); await loadInit(); setMsg(t("Wellplan {p0} terbaca dari tab \"{p5}\": {p1}, {p2} titik s.d. {p3} ft MD, {p4} top formasi.", { p0: x.filename, p1: x.name || x.well || "—", p2: x.n, p3: ft(x.md_max), p4: x.n_formations, p5: x.sheet || "—" })); }
    catch (e: any) { setErr(e.message); }
    setBusy(""); if (planRef.current) planRef.current.value = "";
  };
  const delPlan = async () => {
    if (!confirm(t("Hapus wellplan dari sumur ini?"))) return;
    try { await api.del(`/wells/${wellId}/well-plan`); await loadInit(); } catch (e: any) { setErr(e.message); }
  };
  const delLog = async () => {
    if (!inp?.log_id || !confirm(t("Hapus log ini dari sumur?"))) return;
    try { await api.del(`/wells/${wellId}/oh-logs/${inp.log_id}`); const d = await loadInit(); setInp({ ...inp, log_id: d?.logs[0]?.id ?? "" }); } catch (e: any) { setErr(e.message); }
  };

  const mapTitle = () => title || `${init?.well ?? ""} RIH ${inp?.casing || ""} casing`;
  const save = async () => {
    const body = { title: mapTitle(), inputs: { ...inp, opt }, zones, notes };
    try {
      const x = mapId ? await api.put(`/wells/${wellId}/casing-maps/${mapId}`, body) : await api.post(`/wells/${wellId}/casing-maps`, body);
      setMapId(x.id); setTitle(x.title); await loadInit(); setMsg(t("Tersimpan {p0}.", { p0: wib(x.updated_at, true) }));
    } catch (e: any) { setErr(e.message); }
  };
  const open = (id: string) => {
    const m = init?.maps.find((x: any) => String(x.id) === id);
    if (!m) { setMapId(null); setTitle(""); return; }
    const { opt: o, ...i } = m.inputs || {};
    setMapId(m.id); setTitle(m.title); setInp({ ...inp, ...i }); setOpt(o || {});
    analyze({ ...inp, ...i }, { zones: m.zones, notes: { tight_spot: "", mud: "", break_circ: "", ...m.notes } });
  };
  const delMap = async () => {
    if (!mapId || !confirm(t("Hapus peta tersimpan ini?"))) return;
    try { await api.del(`/wells/${wellId}/casing-maps/${mapId}`); setMapId(null); setTitle(""); await loadInit(); } catch (e: any) { setErr(e.message); }
  };

  const setZ = (i: number, k: keyof Zone, v: any) => setZones(zones.map((z, j) => (j === i ? { ...z, [k]: v } : z)));
  const addZ = () => setZones([...zones, { type: "custom", a: res?.shoe ?? 0, b: res?.td ?? 0, title: t("Alert baru"), color: PALETTE[(zones.length + 4) % PALETTE.length], desc: "", rec: "", level: "ADVISORY", show: true }]);
  // klien 16 Des: hanya alert prioritas di peta & PowerPoint; sisanya tetap di daftar dan bisa ditampilkan lagi
  const shown = useMemo(() => zones.filter((z) => z.show !== false), [zones]);
  const num = useMemo(() => { let k = 0; return zones.map((z) => (z.show !== false ? ++k : null)); }, [zones]);
  const hidden = zones.length - shown.length;

  const ctally = init?.casing_tallies?.find((x: any) => x.name === inp?.casing_tally);
  const heading = res?.phase === "pre" ? PAGE_TITLE_PRE : res?.phase === "post" ? PAGE_TITLE_POST : PAGE_TITLE;
  const subhead = `${init?.well ?? ""} | ${init?.rig ?? t("(rig)")} | RIH ${inp?.casing || ""} casing`;
  const facts = useMemo(() => res ? summary(res) : [], [res]);
  const schOpt = useMemo(() => res && schematic(res, inp?.casing, notes.sch || [], lang === "en"), [res, inp?.casing, notes.sch]); // eslint-disable-line react-hooks/exhaustive-deps
  const trkOpt = useMemo(() => res && tracks(res, shown, showFlt, inp?.leg), [res, shown, showFlt, inp?.leg]);
  // gambar track khusus ekspor: proporsi kotak PDF / PowerPoint (9,5 × 4,9 in), bukan proporsi layar yang hampir persegi
  const trkExport = async () => {
    const ec = await import("echarts");
    const w = 1300, h = Math.round(1300 * 4.9 / 9.5);
    const div = document.createElement("div");
    div.style.cssText = `position:fixed;left:-10000px;top:0;width:${w}px;height:${h}px`;
    document.body.appendChild(div);
    const c = ec.init(div, undefined, { width: w, height: h, renderer: "canvas" });
    try {
      const o: any = tracks(res, shown, showFlt, inp?.leg, { w, h });
      delete o._h;
      c.setOption(o, { notMerge: true });
      return c.getDataURL({ type: "png", pixelRatio: 3, backgroundColor: "#FFFFFF" });
    } finally { c.dispose(); div.remove(); }
  };
  const poF = res?.stats?.po_filtered || {};
  const nFlt = (poF.low_flow || 0) + (poF.on_bottom || 0);

  const pptx = async () => {
    if (!schRef.current || !trkRef.current) return;
    setBusy(t("membuat PowerPoint…"));
    try { await buildPptx({ heading, logo, sub: [subhead, ctally ? `Casing tally ${ctally.name}: ${ctally.n} items, ${Math.round(ctally.length_ft).toLocaleString("en-US")} ft` : ""].filter(Boolean).join(" · "), facts: summary(res, true), team: inp?.team || "", sch: schRef.current, trk: await trkExport(), zones: shown, notes, file: `${init?.well}_RIH_${inp?.casing}_casing_alert_map` }); }
    catch (e: any) { setErr(e.message || String(e)); }
    setBusy("");
  };

  // klien 18 Des: PNG dari PowerPoint pecah → PDF langsung (teks & tabel vektor, grafik 3×)
  const pdf = async () => {
    if (!schRef.current || !trkRef.current) return;
    setBusy(t("membuat PDF…"));
    try {
      const { buildCasingPdf } = await import("../components/casingPdf");
      await buildCasingPdf({ heading, logo, sub: [subhead, ctally ? `Casing tally ${ctally.name}: ${ctally.n} items, ${Math.round(ctally.length_ft).toLocaleString("en-US")} ft` : ""].filter(Boolean).join(" · "),
        facts: summary(res, true), team: inp?.team || "", sch: schRef.current, trk: await trkExport(), zones: shown, notes, file: `${init?.well}_RIH_${inp?.casing}_casing_alert_map` });
    } catch (e: any) { setErr(e.message || String(e)); }
    setBusy("");
  };

  const I = (k: string, label: string, w = 90, type = "number") => (
    <label className="f">{label}<input type={type} step="any" value={inp?.[k] ?? ""} style={{ width: w }} onChange={(e) => setInp({ ...inp, [k]: e.target.value })} /></label>);

  return (
    <>
      <div className="top"><h1>{t("Wellbore Quality & Casing Readiness")}</h1><WellSelect /><span className="sp" />
        {init?.maps?.length > 0 && <label className="row small muted">{t("Peta tersimpan")}<select value={mapId ?? ""} onChange={(e) => open(e.target.value)}><option value="">{t("(baru)")}</option>{init.maps.map((m: any) => <option key={m.id} value={m.id}>{m.title} · {wib(m.updated_at, true)}</option>)}</select></label>}
      </div>
      <Err e={err} />
      {inp && (
        <div className="card" style={{ marginBottom: 12 }}>
          <div className="row" style={{ alignItems: "flex-end" }}>
            {I("casing", t("Casing yang akan di-RIH"), 80, "text")}
            {init?.casing_tallies?.length > 0 && <label className="f">{t("Casing tally")}
              <select value={inp.casing_tally ?? ""} onChange={(e) => { const c = init.casing_tallies.find((x: any) => x.name === e.target.value); setInp({ ...inp, casing_tally: e.target.value, casing: c?.od ? fmtIn(c.od) : inp.casing }); }}>
                <option value="">{t("(tanpa)")}</option>{init.casing_tallies.map((c: any) => <option key={c.name} value={c.name}>{c.name} · {c.n} {t("baris")} · {ft(c.length_ft)} ft</option>)}
              </select></label>}
            {I("shoe", t("Shoe casing terakhir (ft MD)"))}
            {I("td", t("TD (ft MD)"))}
            {I("bit", t("Bit / lubang (in)"), 70)}
            {I("mw", t("MW (ppg)"), 70)}
            <label className="f">{t("Log LWD / OH (GR, caliper, resistivity)")}
              <select value={inp.log_id ?? ""} onChange={(e) => setInp({ ...inp, log_id: e.target.value })}>
                <option value="">{t("(tanpa log)")}</option>
                {init?.logs.map((l: any) => <option key={l.id} value={l.id}>{l.filename} · {ft(l.md_min)}–{ft(l.md_max)} ft{l.source === "realtime" ? ` · ${t("realtime")}${l.offset_ft != null ? ` (−${l.offset_ft} ft)` : ""}` : ""}</option>)}
              </select></label>
            {can("upload") && <><input ref={fileRef} type="file" accept=".las,.LAS,.asc,.ASC,.txt,.TXT,.csv,.CSV,.xlsx,.zip" style={{ display: "none" }} onChange={(e) => upload(e.target.files)} /><button onClick={() => fileRef.current?.click()}>{t("Upload log (LAS / ASCII)")}</button>
              <label className="f" title={t("Untuk log realtime Navita Rec 08 (berbasis waktu): jarak bit → sensor GR / resistivity bila kolom kedalaman sensor kosong. Kosong = 45 ft (BEKA 00257 8,5\": GR realtime cocok dengan GR memory di bit − 45 ft).")}>{t("Offset sensor Rec 08 (ft)")}<input type="number" step="any" style={{ width: 70 }} placeholder="45" value={rtOff} onChange={(e) => setRtOff(e.target.value)} /></label></>}
            {inp.log_id && can("well_edit") && <button onClick={delLog} title={t("Hapus log terpilih")}>×</button>}
            {can("upload") && <><input ref={planRef} type="file" accept=".xlsx,.xlsm,.xls" style={{ display: "none" }} onChange={(e) => uploadPlan(e.target.files)} /><button onClick={() => planRef.current?.click()} title={t("Directional plan / proposal dari DD (Excel). Untuk DLS, inklinasi, tortuosity plan vs aktual dan top formasi; tidak menimpa survey aktual.")}>{init?.plan ? t("Ganti wellplan") : t("Upload wellplan")}</button></>}
            {init?.plan && can("well_edit") && <button onClick={delPlan} title={t("Hapus wellplan")}>×</button>}
            {I("team", t("Label tim (opsional)"), 120, "text")}
            <span className="sp" />
            <button className="pri" onClick={() => analyze()} disabled={!!busy || !inp.shoe || !inp.td || !inp.bit}>{busy || t("Analisa")}</button>
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>
            {t("Otomatis dari geometry/section dan data sumur: open hole = shoe terakhir → TD.")}{" "}
            {init?.ppfg ? t("PPFG v{p0} approved dipakai untuk depleted / collapse / loss.", { p0: init.ppfg.version }) : t("Belum ada PPFG approved: zona depleted / collapse / loss tidak dihitung.")}{" "}
            {!init?.has_survey && t("Belum ada survey: skema sumur kosong.")}{" "}
            {init?.plan ? t("Wellplan: {p0} ({p1} titik s.d. {p2} ft MD, {p3} top formasi).", { p0: init.plan.name || init.plan.filename, p1: init.plan.n, p2: ft(init.plan.md_max), p3: init.plan.n_formations }) : t("Belum ada wellplan: perbandingan plan vs aktual tidak ditampilkan.")}{" "}
            {t("ROP dan ECD per kedalaman dihitung dari data time-based Navita saat mengebor (bit di dasar, pompa hidup, hole depth bertambah). Kejadian pack-off / torque / overpull dari sistem ini; tag saat bor tidak dijadikan alert.")}
          </div>
          <details style={{ marginTop: 6 }}><summary className="small" style={{ cursor: "pointer" }}>{t("Ambang deteksi")}</summary>
            <div className="row" style={{ marginTop: 6 }}>
              {Object.entries(init?.cutoffs || {}).filter(([k]) => CUT_LABEL[k]).map(([k, v]: any) => (
                <label key={k} className="f">{t(CUT_LABEL[k])}<input type="number" step="any" style={{ width: 80 }} placeholder={String(v)} value={opt[k] ?? ""} onChange={(e) => setOpt({ ...opt, [k]: e.target.value })} /></label>))}
              {I("vs_az", t("VS azimuth (°, kosong = otomatis)"), 80)}
            </div></details>
          {ctally && <div className="small" style={{ marginTop: 6 }}>{t("Casing tally {p0}: {p1} baris, panjang total {p2} ft, OD {p3}, ID {p4} in.", { p0: ctally.name, p1: ctally.n, p2: ft(ctally.length_ft), p3: fmtIn(ctally.od), p4: ctally.id ?? "—" })}
            {inp?.td && Math.abs(ctally.length_ft - Number(inp.td)) < 400 && <> {t("Shoe bila dijalankan penuh ≈ {p0} ft MD (TD {p1}).", { p0: ft(ctally.length_ft), p1: ft(Number(inp.td)) })}</>}</div>}
          {msg && <div className="small" style={{ marginTop: 6 }}>{msg}</div>}
        </div>
      )}

      {res && (
        <>
          <div className="card" style={{ marginBottom: 12 }}>
            <div className="row" style={{ alignItems: "flex-start" }}><h2 style={{ margin: "0 0 2px", color: "#1F3B5B" }}>{heading}</h2><span className="sp" />
              {logo && <img src={logo} alt="logo" style={{ maxHeight: 44, maxWidth: 180, objectFit: "contain" }} />}</div>
            <div className="small" style={{ marginBottom: 8, color: "#1F3B5B", fontWeight: 600 }}>{subhead}</div>
            <div className="grid" style={{ gridTemplateColumns: "minmax(260px, 30%) 1fr", alignItems: "start" }}>
              <div><div className="small" style={{ fontWeight: 600 }}>{t("Skema sumur")}</div><EChart option={schOpt} height={trkOpt?._h ?? TRK_H} onReady={(c) => { schRef.current = c; }} /></div>
              <div><EChart option={trkOpt} height={trkOpt?._h ?? TRK_H} onReady={(c) => {
                trkRef.current = c;
                c.off("legendselectchanged");
                c.on("legendselectchanged", (e: any) => setInp((p: any) => ({ ...p, leg: e.selected })));
              }} /></div>
            </div>
            <div className="small muted">{[res.stats.pp_min != null && t("PP min {p0} ppg", { p0: n(res.stats.pp_min, 1) }), res.stats.dp_max != null && t("ΔP maks {p0} psi", { p0: ft(res.stats.dp_max) }),
              res.stats.fg_min != null && t("FG min {p0} ppg", { p0: n(res.stats.fg_min, 1) }), res.stats.sfg_max != null && t("SFG maks {p0} ppg", { p0: n(res.stats.sfg_max, 1) }),
              res.stats.ecd_max != null && t("ECD saat bor maks {p0} ppg", { p0: n(res.stats.ecd_max, 2) }), res.stats.dls_max != null && t("DLS maks {p0}°/100 ft", { p0: n(res.stats.dls_max, 1) }),
              res.stats.rop_med != null && t("ROP median {p0} ft/jam", { p0: ft(res.stats.rop_med) }),
              ...facts].filter(Boolean).join(" · ")}</div>
            {res.tracks.pump && <div className="small muted" style={{ marginTop: 4 }}>{t("Flow aman = model hidraulik annulus (casing {p0} di lubang, PV {p1} / YP {p2}) per posisi shoe casing: ECD di seluruh open hole antara SFG dan FG min − {p3} ppg; ΔECD = tekanan annulus / (0,052 × TVD). Hanya tekanan di annulus yang menaikkan ECD; SPP = annulus + kehilangan di luar annulus (surface, dalam casing, float){p4}. Titik oranye = melewati batas bila SPP di atas model (restriksi / pack-off) ada di annulus; merah = melewati batas menurut model.",
              { p0: res.tracks.pump.casing || "", p1: res.tracks.pump.pv, p2: res.tracks.pump.yp, p3: res.tracks.pump.margin,
                p4: res.tracks.pump.c != null ? t(", dikalibrasi dari SPP aktual run casing") : t(" (belum terkalibrasi: tidak ada data SPP run casing)") })}
              {" "}{res.tracks.pump.cal ? t("Gesekan annulus dikalibrasi ×{p0} dari ECD terukur saat bor (median ΔECD terukur {p1} vs model {p2} ppg, {p3} titik, ±{p4} gpm, {p5}).",
                { p0: res.tracks.pump.cal.f, p1: res.tracks.pump.cal.meas, p2: res.tracks.pump.cal.model, p3: res.tracks.pump.cal.n, p4: res.tracks.pump.cal.q, p5: res.tracks.pump.cal.string || "" })
                : t("Belum dikalibrasi ke ECD terukur (tidak ada ECD / flow saat bor atau tabel MW).")}</div>}
            {res.tracks.surge && <div className="small muted" style={{ marginTop: 4 }}>{t("Kecepatan maks = model surge / swab steady-state (perkiraan): RIH casing {p0} {p1} sampai EMW = FG − {p2} ppg; POOH {p3} (float tertutup) sampai EMW = PP + {p4} ppg. Reologi PV {p5} / YP {p6}{p7}, lubang = ukuran bit (tanpa caliper). Angka = kecepatan gerak puncak; detik per joint/stand di alert memakai rata-rata = puncak / {p8}. Garis di {p9} ft/mnt = tidak membatasi.",
              { p0: res.tracks.surge.casing || "", p1: res.tracks.surge.closed ? t("float tertutup") : t("auto-fill"), p2: res.tracks.surge.surge_margin, p3: res.tracks.surge.string || "—", p4: res.tracks.surge.swab_margin,
                p5: res.tracks.surge.pv, p6: res.tracks.surge.yp, p7: res.tracks.surge.rheo_src === "section" ? t(" dari Section & lubang") : t(" contoh (isi PV/YP di Section & lubang)"), p8: res.tracks.surge.peak_factor, p9: res.tracks.surge.cap })}</div>}
            {nFlt > 0 && <div className="small muted" style={{ marginTop: 4 }}>
              {poF.on_bottom > 0
                ? t("{p0} dari {p1} indikasi pack-off tidak dipakai (bukan pack-off): {p2} saat pompa belum penuh (flow < {p3}× flow normal), {p4} saat bor dengan SPP naik < {p5}% (tekanan motor saat bit di dasar). Pack-off berulang di kedalaman yang sama tetap dipakai.", { p0: nFlt, p1: res.stats.po_total, p2: poF.low_flow || 0, p3: res.opt.po_min_flow_frac, p4: poF.on_bottom || 0, p5: res.opt.po_onbottom_pct })
                : t("{p0} dari {p1} indikasi pack-off tidak dipakai: terjadi saat pompa belum penuh (flow < {p2}× flow normal). Pack-off berulang di kedalaman yang sama tetap dipakai.", { p0: nFlt, p1: res.stats.po_total, p2: res.opt.po_min_flow_frac })}{" "}
              <label className="row" style={{ display: "inline-flex", gap: 4 }}><input type="checkbox" checked={showFlt} onChange={(e) => setShowFlt(e.target.checked)} />{t("tampilkan di track (titik kosong)")}</label></div>}
          </div>

          {res.window && <div className="card" style={{ marginBottom: 12 }}>
            <h3 style={{ margin: "0 0 6px" }}>{t("Rentang waktu data")}</h3>
            <div className="small">{t("Saat bor: {p0} → TD {p1} · Setelah TD: {p1} → {p2}", { p0: wib(res.window.start, true), p1: wib(res.window.td, true), p2: wib(res.window.end, true) })}
              {" "}<span className="muted">{t("Otomatis dari kedalaman shoe dan TD; setelah TD berakhir saat section berikutnya mulai dibor atau pada data terakhir. Isi start / stop time untuk mengubah, lalu Analisa.")}</span></div>
            <div className="row" style={{ marginTop: 6, alignItems: "flex-end" }}>
              <label className="f">{t("Start time saat bor (WIB)")}<input type="datetime-local" value={inp?.t_start ?? ""} placeholder={toWibInput(res.window.auto.start)} onChange={(e) => setInp({ ...inp, t_start: e.target.value })} /></label>
              <label className="f">{t("Stop time setelah TD (WIB)")}<input type="datetime-local" value={inp?.t_end ?? ""} onChange={(e) => setInp({ ...inp, t_end: e.target.value })} /></label>
              {(inp?.t_start || inp?.t_end) && <button onClick={() => { const i = { ...inp, t_start: "", t_end: "" }; setInp(i); analyze(i); }}>{t("Kembali ke otomatis")}</button>}
              <button className="pri" onClick={() => analyze()} disabled={!!busy}>{t("Analisa")}</button>
              <span className="muted small">{t("Otomatis: {p0} → {p1}", { p0: wib(res.window.auto.start, true), p1: wib(res.window.auto.end, true) })}</span>
            </div>
            {res.runs?.length > 0 && <table className="plan" style={{ marginTop: 8 }}>
              <thead><tr><th>#</th><th>{t("Trip setelah TD")}</th><th>{t("Waktu (WIB)")}</th><th>{t("Bit (ft MD)")}</th><th title={t("Jarak bit antar sambungan: casing per joint ±40 ft, DP per stand ±61 ft")}>{t("Jarak sambungan (ft)")}</th><th>{t("Overpull / tag")}</th><th>{t("Dipakai sebagai")}</th></tr></thead>
              <tbody>{res.runs.map((x: any, k: number) => (
                <tr key={x.start}><td>{k + 1}</td><td>{t(x.label)}</td><td className="small">{wib(x.start, true)} → {wib(x.end, true)}</td><td>{ft(x.bit_min)}–{ft(x.bit_max)}</td><td>{x.step_ft != null ? n(x.step_ft, 0) : "—"}</td>
                  <td>{x.n ? `${x.n.overpull} / ${x.n.tag}` : "0 / 0"}</td>
                  <td><select value={x.kind} onChange={(e) => { const i = { ...inp, run_kinds: { ...(inp?.run_kinds || {}), [x.start]: e.target.value } }; setInp(i); analyze(i); }}>
                    {Object.entries(RUN_KIND).map(([k2, v]) => <option key={k2} value={k2}>{t(v)}</option>)}</select>{x.kind !== x.auto && <span className="muted small"> {t("(otomatis: {p0})", { p0: t(RUN_KIND[x.auto]) })}</span>}</td></tr>))}</tbody>
            </table>}
          </div>}

          <div className="card" style={{ marginBottom: 12 }}>
            <div className="row"><h3 style={{ margin: 0 }}>{t("Alert persiapan running casing")}</h3>
              <span className="lvl" style={{ background: LVL.WARNING + "22", color: LVL.WARNING }}>{shown.filter((z) => z.level === "WARNING").length} WARNING</span>
              <span className="lvl" style={{ background: LVL.ADVISORY + "22", color: "#8A6500" }}>{shown.filter((z) => z.level !== "WARNING").length} ADVISORY</span>
              {hidden > 0 && <span className="segs"><button className={`seg${all ? "" : " on"}`} onClick={() => setAll(false)}>{t("Prioritas ({p0})", { p0: shown.length })}</button><button className={`seg${all ? " on" : ""}`} onClick={() => setAll(true)}>{t("Semua ({p0})", { p0: zones.length })}</button></span>}
              <span className="muted small">{hidden > 0 ? t("{p0} alert lain disembunyikan dari peta & PowerPoint (risiko lebih kecil); centang kolom Peta untuk menampilkan.", { p0: hidden }) + " " : ""}{t("Dari data saat bor; rekomendasi terisi otomatis dan bisa diedit. Hapus alert yang tidak relevan.")}</span><span className="sp" />
              <button onClick={() => addZ()}>{t("+ Alert")}</button></div>
            {zones.length === 0 ? <p className="muted small">{t("Tidak ada alert dari data yang tersedia.")}</p> : (
              <div style={{ overflowX: "auto", marginTop: 8 }}>
                <table className="plan" style={{ width: "100%" }}>
                  <thead><tr><th>#</th><th title={t("Tampil di peta & PowerPoint")}>{t("Peta")}</th><th>{t("Level")}</th><th>{t("Alert")}</th><th>{t("Interval (ft MD)")}</th><th>{t("Bukti dari data")}</th><th>{t("Rekomendasi")}</th><th /></tr></thead>
                  <tbody>{zones.map((z, i) => (all || z.show !== false) && (
                    <tr key={i} style={{ verticalAlign: "top", opacity: z.show === false ? 0.55 : 1 }}>
                      <td>{num[i] != null ? <span style={{ background: hex(z.color), color: "#fff", borderRadius: 10, padding: "0 7px", fontWeight: 700 }}>{num[i]}</span> : <span className="muted">–</span>}</td>
                      <td><input type="checkbox" checked={z.show !== false} onChange={(e) => setZ(i, "show", e.target.checked)} /></td>
                      <td><select value={z.level} onChange={(e) => setZ(i, "level", e.target.value)} style={{ color: LVL[z.level] || "#8A6500", fontWeight: 600 }}><option value="WARNING">WARNING</option><option value="ADVISORY">ADVISORY</option></select></td>
                      <td><input value={z.title} onChange={(e) => setZ(i, "title", e.target.value)} style={{ width: 200, fontWeight: 600, color: hex(z.color) }} /></td>
                      <td style={{ whiteSpace: "nowrap" }}><input type="number" value={z.a} onChange={(e) => setZ(i, "a", Number(e.target.value))} style={{ width: 70 }} />–<input type="number" value={z.b} onChange={(e) => setZ(i, "b", Number(e.target.value))} style={{ width: 70 }} /></td>
                      <td><textarea value={z.desc} onChange={(e) => setZ(i, "desc", e.target.value)} rows={3} style={{ width: 260 }} /></td>
                      <td><textarea value={z.rec} placeholder={t("Ketik rekomendasi…")} onChange={(e) => setZ(i, "rec", e.target.value)} rows={3} style={{ width: 340 }} /></td>
                      <td><button onClick={() => setZones(zones.filter((_, j) => j !== i))} title={t("Hapus alert")}>×</button></td>
                    </tr>))}</tbody>
                </table>
              </div>)}
          </div>

          <div className="card" style={{ marginBottom: 12 }}>
            <h3 style={{ margin: "0 0 6px" }}>{t("Wiper trip, conditioning & break circulation")}</h3>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr 1fr" }}>
              <label className="f">{t("Tight spot / overpull")}<textarea rows={4} value={notes.tight_spot} onChange={(e) => setNotes({ ...notes, tight_spot: e.target.value })} /></label>
              <label className="f">{t("Mud conditioning")}<textarea rows={4} value={notes.mud} placeholder={t("mis. sirkulasi 2× BU, spot HiVis + lubricant")} onChange={(e) => setNotes({ ...notes, mud: e.target.value })} /></label>
              <label className="f">{t("Rekomendasi kedalaman break circulation")}<textarea rows={4} value={notes.break_circ} onChange={(e) => setNotes({ ...notes, break_circ: e.target.value })} /></label>
            </div>
            {/* klien 20 Des: catatan / highlight di skema sumur (ikut tersimpan, PNG, PDF, PowerPoint) */}
            <div style={{ marginTop: 10 }}>
              <div className="small" style={{ fontWeight: 600 }}>{t("Catatan / highlight di skema sumur")}</div>
              {(notes.sch || []).map((x, k) => (
                <div key={k} className="row" style={{ gap: 6, marginTop: 4 }}>
                  <input type="number" step="any" style={{ width: 90 }} placeholder="MD (ft)" value={Number.isFinite(x.md) ? x.md : ""}
                    onChange={(e) => setNotes({ ...notes, sch: (notes.sch || []).map((y, j) => (j === k ? { ...y, md: e.target.value === "" ? NaN : Number(e.target.value) } : y)) })} />
                  <input style={{ flex: 1, minWidth: 220 }} maxLength={120} placeholder={t("mis. Tight spot, overpull 20 klb")} value={x.text}
                    onChange={(e) => setNotes({ ...notes, sch: (notes.sch || []).map((y, j) => (j === k ? { ...y, text: e.target.value } : y)) })} />
                  <select value={x.color} onChange={(e) => setNotes({ ...notes, sch: (notes.sch || []).map((y, j) => (j === k ? { ...y, color: e.target.value } : y)) })}>
                    {SCH_COLORS.map(([c, nm]) => <option key={c} value={c}>{t(nm)}</option>)}
                  </select>
                  <button onClick={() => setNotes({ ...notes, sch: (notes.sch || []).filter((_, j) => j !== k) })} title={t("Hapus catatan")}>×</button>
                </div>))}
              <button style={{ marginTop: 4 }} disabled={(notes.sch || []).length >= 30} onClick={() => setNotes({ ...notes, sch: [...(notes.sch || []), { md: NaN, text: "", color: "#F2C94C" }] })}>{t("+ Tambah catatan skema")}</button>
              <span className="small muted">{" "}{t("Tampil sebagai label berwarna di kedalaman itu pada skema sumur; ikut tersimpan bersama peta dan ikut di PNG, PDF, dan PowerPoint.")}</span>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <label className="f">{t("Nama peta")}<input value={title} placeholder={mapTitle()} onChange={(e) => setTitle(e.target.value)} style={{ width: 280 }} /></label>
              {can("report") && <button className="pri" onClick={save}>{mapId ? t("Simpan perubahan") : t("Simpan peta")}</button>}
              {mapId && can("report_delete") && <button className="danger" onClick={delMap}>{t("Hapus peta")}</button>}
              <span className="sp" />
              <button onClick={pdf} disabled={!!busy} title={t("PDF tajam untuk dikirim ke grup rig (kirim sebagai Dokumen di WhatsApp)")}>{t("⬇ Download PDF")}</button>
              <button className="pri" onClick={pptx} disabled={!!busy}>{t("⬇ Download PowerPoint")}</button>
            </div>
            <div className="small muted" style={{ marginTop: 6 }}>{t("PowerPoint: slide peta (skema + track + catatan) dan tabel alert dengan rekomendasi (berlanjut ke slide berikutnya bila panjang). Teks bisa diedit di PowerPoint, lalu simpan sebagai PDF untuk grup rig.")} {t("PDF: isi sama, siap kirim tanpa diedit; tetap tajam saat di-zoom.")}</div>
          </div>
          <p className="note">{t("Alert dan rekomendasi adalah usulan dari data (PPFG, survey, ECD, ROP, kejadian saat bor, OH log) untuk ditinjau RTO, bukan keputusan operasi.")}{" "}<a href="/rathole">{t("Studi kasus rathole (lama)")}</a></p>
        </>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ grafik */
const TRK_H = 560;
/** skala inklinasi dari min–max aktual (dibulatkan ke 5°) supaya lengkungnya terlihat (klien 16 Des) */
// klien 19 Des: resistivity KOTABATAK 98 % di 0,47–7,5 ohm.m tapi ada spike 1.000 → sumbu otomatis 0,1–1.000 dan kurva
// tertekan. Batas = persentil 1–99 % dibulatkan ke dekade; spike di luar batas terpotong di tepi track.
export function resRange(v: any[]) {
  const x = (v.filter((a) => a != null && a > 0) as number[]).sort((a, b) => a - b);
  if (x.length < 5) return {};
  const q = (p: number) => x[Math.min(x.length - 1, Math.max(0, Math.round(p * (x.length - 1))))];
  const lo = Math.pow(10, Math.floor(Math.log10(q(0.01)))), hi = Math.pow(10, Math.ceil(Math.log10(q(0.99))));
  return { min: lo, max: hi > lo ? hi : lo * 10 };
}

function incRange(v: any[]) {
  const x = v.filter((a) => a != null) as number[];
  if (!x.length) return {};
  const lo = Math.floor(Math.min(...x) / 5) * 5, hi = Math.ceil(Math.max(...x) / 5) * 5;
  return { min: lo, max: hi > lo ? hi : lo + 5 };
}

/** Klien 20 Des (contoh HTML): pipa tebal + halo, open hole diwarnai per zona PPFG, callout 2 baris, top formasi dari
 *  wellplan, dan catatan / highlight pengguna (`notes.sch`). */
const SCH_COLORS: [string, string][] = [["#F2C94C", "Kuning"], ["#F4A3A3", "Merah"], ["#9CC3F5", "Biru"], ["#A8DDB5", "Hijau"], ["#D7B8F3", "Ungu"]];
const SCH_ZONE: Record<string, { c: string; id: string; en: string }> = {
  collapse: { c: "#B8926A", id: "Collapse (SFG > MW)", en: "Collapse (SFG > MW)" },
  low_fg: { c: "#E8A0A0", id: "Low FG", en: "Low FG" },
  depleted: { c: "#F2B544", id: "Depleted ΔP > batas", en: "Depleted ΔP > limit" },
};
function schematic(r: any, casing: string, notesSch: SchNote[] = [], en = false) {
  const s = r.schematic;
  if (!s?.md?.length) return { title: { text: t("Belum ada survey"), left: "center", top: "middle", textStyle: { color: "#8A94A3", fontSize: 13 } } };
  const pts = s.md.map((m: number, i: number) => [s.vs[i], s.tvd[i], m]);
  const at = (m: number) => {   // [vs, tvd] di MD m (interpolasi survey)
    const k = s.md.findIndex((x: number) => x >= m);
    if (k <= 0) return k === 0 ? [s.vs[0], s.tvd[0]] : [s.vs[s.md.length - 1], s.tvd[s.md.length - 1]];
    const f = (m - s.md[k - 1]) / (s.md[k] - s.md[k - 1] || 1);
    return [s.vs[k - 1] + f * (s.vs[k] - s.vs[k - 1]), s.tvd[k - 1] + f * (s.tvd[k] - s.tvd[k - 1])];
  };
  const seg = (a: number, b: number) => [[...at(a), a], ...pts.filter((p: any) => p[2] > a && p[2] < b), [...at(b), b]];
  const cased = seg(0, r.shoe), oh = seg(r.shoe, r.td);
  const vsMin = Math.min(...s.vs), vsMax = Math.max(...s.vs), tvdMax = Math.max(...s.tvd);
  // label di kolom kiri bila titik lewat 20 % lebar dari kiri (panel skema sempit: label di kanan terpotong)
  const right = (vs: number) => (vsMax - vsMin < 1 ? false : vs > vsMin + (vsMax - vsMin) * 0.2);
  const co = s.callouts || {};
  const rich = (c: string) => ({ h: { color: c, fontWeight: 700, fontSize: 11, lineHeight: 15 }, d: { color: "#3E4A57", fontSize: 10, lineHeight: 13 } });
  type Lab = { vs: number; tvd: number; md: number; head: string; sub: string; color: string; note?: boolean };
  const labs: Lab[] = [];
  const call = (c: any, head: string, sub: string, color: string) => { if (c) labs.push({ vs: c.vs, tvd: c.tvd, md: c.md, head, sub, color }); };
  const L = (id: string, e: string) => (en ? e : t(id));
  const kopSub = co.build_to ? (en ? `build to ${n(co.build_to.inc, 1)}° inc at ${ft(co.build_to.md)}'` : t("build ke {p0}° inc di {p1}'", { p0: n(co.build_to.inc, 1), p1: ft(co.build_to.md) })) : "";
  const shoeSub = `TVD ${ft(co.shoe?.tvd)}'` + (co.shoe?.vertical_from != null ? ` | ${en ? "vertical (<1°) from" : t("vertikal (<1°) sejak")} ${ft(co.shoe.vertical_from)}'` : co.shoe ? ` | inc ${n(co.shoe.inc, 1)}°` : "");
  call(co.kop, `KOP ${ft(co.kop?.md)}' MD`, kopSub, "#1AA39A");
  if (co.max_inc && Math.abs(co.max_inc.md - (co.td?.md ?? -1e9)) > 50 && Math.abs(co.max_inc.md - (co.build_to?.md ?? -1e9)) > 30)
    call(co.max_inc, `${L("inc maks", "max inc")} ${n(co.max_inc.inc, 1)}°`, `@ ${ft(co.max_inc.md)}' MD`, "#5B6775");
  call(co.shoe, `${L("shoe", "shoe")} ${ft(co.shoe?.md)}' MD`, shoeSub, "#2E75B6");
  if (co.top_depleted) call(co.top_depleted, `${L("Top depleted", "Top depleted")} ${ft(co.top_depleted.md)}' MD`, co.top_depleted.pp_min != null ? `PP min ${n(co.top_depleted.pp_min, 1)} ppg` : "", "#C98A14");
  call(co.td, `TD ${ft(co.td?.md)}' MD`, `TVD ${ft(co.td?.tvd)}' | inc ${n(co.td?.inc, 1)}°`, "#1F3B5B");
  notesSch.filter((x) => x.md != null && isFinite(x.md) && x.text).forEach((x) => { const [vs, tvd] = at(x.md); labs.push({ vs, tvd, md: x.md, head: `${ft(x.md)}' · ${x.text}`, sub: "", color: x.color || "#F2C94C", note: true }); });
  // tata letak label bertingkat (klien 20 Des: sumur horizontal → TD, top depleted, catatan berdekatan di ujung): urut TVD,
  // jarak minimal per label, lalu didorong naik bila melewati dasar; garis penunjuk dari titik ke label
  const yMax = tvdMax * 1.12, hOf = (l: Lab) => tvdMax * (l.sub ? 0.085 : 0.055);
  labs.sort((a, b) => a.tvd - b.tvd);
  const ys = labs.map((l) => l.tvd);
  for (let k = 1; k < ys.length; k++) ys[k] = Math.max(ys[k], ys[k - 1] + hOf(labs[k - 1]));
  for (let k = ys.length - 1; k >= 0; k--) ys[k] = Math.min(ys[k], k === ys.length - 1 ? yMax - hOf(labs[k]) * 0.6 : ys[k + 1] - hOf(labs[k]));
  const range = Math.max(1, vsMax - vsMin);
  const ax = (l: Lab) => (right(l.vs) ? vsMin - range * 0.08 : l.vs + range * 0.12);   // label di kiri untuk titik di separuh kanan
  const leader = labs.map((l, k) => ({ type: "line", silent: true, z: 5, symbol: "none", lineStyle: { color: "#9AA5B1", width: 1 }, data: [[l.vs, l.tvd], [ax(l), ys[k]]] }));
  const marks = labs.filter((l) => !l.note).map((l) => ({ value: [l.vs, l.tvd, l.md], symbolSize: 11, itemStyle: { color: l.color, borderColor: "#FFFFFF", borderWidth: 2 }, label: { show: false } }));
  const pins = labs.filter((l) => l.note).map((l) => ({ value: [l.vs, l.tvd, l.md], symbol: "pin", symbolSize: 18, itemStyle: { color: l.color }, label: { show: false } }));
  const texts = labs.map((l, k) => ({ value: [ax(l), ys[k], l.md], symbolSize: 1, itemStyle: { color: "transparent" },
    label: l.note ? { show: true, position: "right", distance: 2, formatter: l.head, backgroundColor: l.color, color: "#1B2430", padding: [3, 6], borderRadius: 3, fontSize: 10, fontWeight: 600 }
      : { show: true, position: "right", distance: 2, formatter: `{h|${l.head}}${l.sub ? `\n{d|${l.sub}}` : ""}`, rich: rich(l.color), backgroundColor: "rgba(255,255,255,0.85)", padding: [1, 3] } }));
  // top formasi / casing point wellplan: tanda kecil, label dijarangkan (jarak minimal ±4 % tinggi TVD)
  let lv = -1e9, lt = -1e9;
  const vsR = Math.max(1, vsMax - vsMin);
  const fm = (s.markers || []).filter((m: any) => m.kind === "formation" && m.md >= r.shoe - 50).map((m: any) => {
    const show = Math.hypot((m.vs - lv) / vsR, (m.tvd - lt) / Math.max(1, tvdMax)) >= 0.06; if (show) { lv = m.vs; lt = m.tvd; }
    return { value: [m.vs, m.tvd, m.md], symbol: "rect", symbolSize: [10, 2], itemStyle: { color: "#6B7785" },
      label: { show, position: right(m.vs) ? "left" : "right", distance: 6, formatter: `${m.name} ${ft(m.md)}'`, color: "#6B7785", fontSize: 9 } };
  });
  const zs = (s.zones || []).slice().sort((a: any, b: any) => ["collapse", "low_fg", "depleted"].indexOf(a.kind) - ["collapse", "low_fg", "depleted"].indexOf(b.kind));
  const used = [...new Set(zs.map((z: any) => z.kind))] as string[];
  const zName = (k: string) => (en ? SCH_ZONE[k].en : t(SCH_ZONE[k].id));
  const tube = (data: any[], color: string, w: number, name?: string, z = 2) => ({ type: "line", data, showSymbol: false, silent: true, z, lineStyle: { width: w, color, cap: "round", join: "round" }, itemStyle: { color }, ...(name ? { name } : {}) });
  const nmCas = en ? "Casing" : t("Casing"), nmOh = en ? `Open hole${casing ? ` → ${casing}` : ""}` : t("Open hole {p0}", { p0: casing ? `→ ${casing}` : "" });
  return {
    animation: false, grid: { left: 58, right: 24, top: 14, bottom: 74 },
    legend: { bottom: 0, left: 0, icon: "rect", itemWidth: 14, itemHeight: 8, textStyle: { fontSize: 10, color: "#3E4A57" }, data: [nmCas, nmOh, ...used.map(zName)] },
    tooltip: { ...TIP, trigger: "item", formatter: (p: any) => p.value?.[2] != null ? `MD ${ft(p.value[2])} ft<br/>TVD ${ft(p.value[1])} ft · VS ${ft(p.value[0])} ft` : "" },
    xAxis: { type: "value", ...AX, name: t("Vertical section (ft)"), nameLocation: "middle", nameGap: 22, scale: true, min: (v: any) => Math.floor((Math.min(v.min, vsMin - range * 0.1)) / 250) * 250 },
    yAxis: { type: "value", ...AX, inverse: true, name: "TVD (ft)", nameLocation: "middle", nameGap: 44, min: 0, max: (v: any) => Math.ceil(Math.max(v.max, yMax) / 500) * 500 },
    series: [
      tube(pts.filter((p: any) => p[2] <= r.td), "rgba(91,122,153,0.18)", 18, undefined, 1),
      tube(cased, "#4F6D8C", 9, nmCas),
      tube(oh, "#9DBF9E", 8, nmOh),
      ...zs.map((z: any) => tube(seg(Math.max(z.a, r.shoe), Math.min(z.b, r.td)), SCH_ZONE[z.kind].c, 8, zName(z.kind), 3)),
      // label digeser vertikal bila bertumpuk (sumur horizontal: TD, top depleted, dan top formasi berdekatan di ujung)
      { type: "scatter", data: fm, z: 4, silent: true, labelLayout: { hideOverlap: true } },
      ...leader,
      { type: "scatter", data: marks, z: 6 },
      { type: "scatter", data: pins, z: 7 },
      { type: "scatter", data: texts, z: 8, silent: true },
    ],
  };
}

/** ringkasan di bawah peta & PowerPoint (klien 17 Des: drilling hours, plan vs aktual) */
function summary(r: any, en = false) {
  const S = r.stats, h = S.hours, P = S.plan_tort_oh != null;
  const L = (id: string, e: string, v?: Record<string, unknown>) => (en ? e.replace(/\{(p\d)\}/g, (_, k) => String(v?.[k] ?? "")) : t(id, v));
  const out: string[] = [];
  const W = r.window;
  if (W && en) out.push(`Data: drilling ${wib(W.start, true)} → TD ${wib(W.td, true)}; after TD to ${wib(W.end, true)}`);
  // klien 20 Des: open hole berhenti saat casing sampai dasar (atau stop time), bukan data terakhir
  if (h) out.push(L(h.oh_end === "casing" ? "Drilling on-bottom {p0} jam (ROP rata-rata {p1} ft/jam); bor keluar shoe → TD {p2} jam; open hole s.d. casing di dasar {p3} jam ({p4})"
      : h.oh_end === "stop" ? "Drilling on-bottom {p0} jam (ROP rata-rata {p1} ft/jam); bor keluar shoe → TD {p2} jam; open hole s.d. stop time {p3} jam"
      : "Drilling on-bottom {p0} jam (ROP rata-rata {p1} ft/jam); bor keluar shoe → TD {p2} jam; open hole s.d. data terakhir {p3} jam",
    h.oh_end === "casing" ? "On-bottom drilling {p0} h (avg ROP {p1} ft/h); shoe drill-out → TD {p2} h; open hole until casing on bottom {p3} h ({p4})"
      : h.oh_end === "stop" ? "On-bottom drilling {p0} h (avg ROP {p1} ft/h); shoe drill-out → TD {p2} h; open hole to stop time {p3} h"
      : "On-bottom drilling {p0} h (avg ROP {p1} ft/h); shoe drill-out → TD {p2} h; open hole to last data {p3} h",
    { p0: n(h.on_bottom_h, 1), p1: ft(h.rop_avg), p2: h.section_h != null ? n(h.section_h, 1) : "—", p3: h.oh_h != null ? n(h.oh_h, 1) : "—", p4: wib(h.last, true) }));
  if (S.tort_oh != null) out.push(P
    ? L("Tortuosity open hole aktual {p0}° vs plan {p1}° (TI {p2} vs {p3}°/100 ft)", "Open-hole tortuosity actual {p0}° vs plan {p1}° (TI {p2} vs {p3}°/100 ft)",
        { p0: n(S.tort_oh, 1), p1: n(S.plan_tort_oh, 1), p2: n(S.ti_oh, 2), p3: n(S.plan_ti_oh, 2) })
    : L("Tortuosity open hole {p0}° (TI {p1}°/100 ft), total dari permukaan {p2}°", "Open-hole tortuosity {p0}° (TI {p1}°/100 ft), {p2}° total from surface",
        { p0: n(S.tort_oh, 1), p1: n(S.ti_oh, 2), p2: n(S.tort_total, 1) }));
  if (S.dls_max != null && S.plan_dls_max != null) out.push(L("DLS maks aktual {p0} vs plan {p1}°/100 ft", "Max DLS actual {p0} vs plan {p1}°/100 ft", { p0: n(S.dls_max, 1), p1: n(S.plan_dls_max, 1) }));
  const SG = r.tracks.surge;
  if (S.rih_min?.v != null) out.push(L("Surge: RIH casing {p0} maks {p1} ft/menit (puncak) saat shoe di {p2} ft, {p3}", "Surge: casing {p0} max running speed {p1} ft/min (peak) with the shoe at {p2} ft, {p3}",
    { p0: SG?.casing || "", p1: ft(S.rih_min.v), p2: ft(S.rih_min.md), p3: SG?.closed ? "closed-end" : "auto-fill" }));
  if (S.pooh_min?.v != null) out.push(L("Swab: POOH maks {p0} ft/menit (puncak) saat bit di {p1} ft", "Swab: max POOH speed {p0} ft/min (peak) with the bit at {p1} ft", { p0: ft(S.pooh_min.v), p1: ft(S.pooh_min.md) }));
  // klien 19 Des: ECD washdown per flow vs FG min / SFG / PP (model hidraulik annulus)
  for (const pf of r.tracks.pump?.prof || []) out.push(L(
    "Washdown {p0} gpm: ECD maks {p1} ppg; {p2}", "Washdown {p0} gpm: max ECD {p1} ppg; {p2}",
    { p0: ft(pf.q), p1: n(pf.ecd_max, 2), p2: pf.fg_over_from != null
      ? (en ? `over FG min − ${r.tracks.pump.margin} from ${ft(pf.fg_over_from)} ft (worst ${n(pf.fg_margin, 2)} ppg at ${ft(pf.fg_md)} ft)`
            : t("melewati FG min − {p0} mulai {p1} ft (terburuk {p2} ppg di {p3} ft)", { p0: r.tracks.pump.margin, p1: ft(pf.fg_over_from), p2: n(pf.fg_margin, 2), p3: ft(pf.fg_md) }))
      : pf.fg_margin != null ? (en ? `margin to FG min − ${r.tracks.pump.margin} at least ${n(pf.fg_margin, 2)} ppg (${ft(pf.fg_md)} ft)`
            : t("margin ke FG min − {p0} paling kecil {p1} ppg ({p2} ft)", { p0: r.tracks.pump.margin, p1: n(pf.fg_margin, 2), p2: ft(pf.fg_md) })) : "—" }
    ) + (pf.below_sfg ? (en ? "; below SFG in part of the open hole" : t("; di bawah SFG di sebagian open hole")) : ""));
  const RJ = S.rih;
  if (RJ) out.push(L("RIH casing: {p0} joint ({p1} di open hole), {p2} di atas batas surge, puncak median open hole {p3} ft/menit; {p4} joint dengan pompa (washdown) tidak dinilai",
    "Casing run: {p0} joints ({p1} in open hole), {p2} above the surge limit, median open-hole peak {p3} ft/min; {p4} joints with pumps on (washdown) not assessed",
    { p0: RJ.n, p1: RJ.oh, p2: RJ.over, p3: RJ.peak_med_oh ?? "—", p4: RJ.pump }));
  const PO = S.pooh;
  if (PO) out.push(L("POOH setelah TD: {p0} stand, {p1} di atas batas swab; {p2}", "POOH after TD: {p0} stands, {p1} above the swab limit; {p2}",
    { p0: PO.n, p1: PO.over, p2: !PO.tt ? (en ? "no trip tank data (hole fill not checked)" : t("trip tank kosong (hole fill tidak dicek)"))
      : PO.fill_n ? (en ? `hole fill median ${n(PO.fill_ratio_med, 1)}× steel displacement, ${PO.fill_short} short block(s)` : t("hole fill median {p0}× perpindahan baja, {p1} blok kurang", { p0: n(PO.fill_ratio_med, 1), p1: PO.fill_short }))
      : (en ? "too few stands for a hole-fill check" : t("stand terlalu sedikit untuk cek hole fill")) }));
  if (!en) out.push(t("{p0} indikasi kondisi lubang saat bor", { p0: (r.tracks.events || []).filter((e: any) => !e.filtered).length }));
  return out;
}

function tracks(r: any, zones: Zone[], showFlt = false, leg?: Record<string, boolean> | null, size?: { w: number; h: number }) {
  const T = r.tracks;
  const PL = T.plan && T.plan.md?.length ? T.plan : null;
  const lg = T.log && T.log.md?.length ? T.log : null;
  const hasPP = T.pp && T.pp.some((v: any) => v != null);
  const dr = T.drill && T.drill.md?.length ? T.drill : null;
  const hasRop = dr && dr.rop.some((v: any) => v != null);
  const hasEcd = dr && dr.ecd.some((v: any) => v != null);
  const sv = T.survey && T.survey.md?.length ? T.survey : null;
  const rows: { key: string; name: string; h: number }[] = [];
  if (lg && lg.gr.some((v: any) => v != null)) rows.push({ key: "gr", name: "GR (API)", h: 1 });
  if (lg && lg.cal.some((v: any) => v != null)) rows.push({ key: "cal", name: t("Caliper (in)"), h: 1 });
  if (lg && lg.res?.some((v: any) => v != null)) rows.push({ key: "res", name: "Res (ohm.m)", h: lg.res_all && Object.keys(lg.res_all).length > 1 ? 1.3 : 1 });
  // klien 20 Des: track ppg terlalu kecil → lebih tinggi, garis lebih tebal; profil washdown pindah ke track sendiri;
  // overbalance ΔP = 0,052 × (MW − PP) × TVD digambar (contoh HTML klien), arsir oranye di atas batas
  if (hasPP || hasEcd) rows.push({ key: "pp", name: "ppg", h: 2.2 });
  const hasOb = T.dp && T.dp.some((v: any) => v != null);
  if (hasOb) rows.push({ key: "ob", name: t("Overbalance (psi)"), h: 1 });
  const hasPwe = !!T.pump?.prof?.length;
  if (hasPwe) rows.push({ key: "pwe", name: t("ECD washdown (ppg)"), h: 1.2 });
  const sg = T.surge && T.surge.md?.length && (T.surge.rih || T.surge.pooh) ? T.surge : null;
  const po = T.pooh && T.pooh.stands?.length ? T.pooh : null;
  const rj = T.rih && T.rih.joints?.length ? T.rih : null;
  if (sg || po || rj) rows.push({ key: "sg", name: t("Kec. maks (ft/mnt)"), h: 0.9 });
  const pw = T.pump && T.pump.rows?.length ? T.pump : null;
  if (pw) rows.push({ key: "pw", name: t("Flow aman (gpm)"), h: 0.9 });
  if (hasRop) rows.push({ key: "rop", name: t("ROP (ft/jam)"), h: 0.9 });
  if (sv && sv.inc?.some((v: any) => v != null)) rows.push({ key: "inc", name: "Inc (°)", h: 0.6 });
  if (sv) rows.push({ key: "dls", name: "DLS °/100ft", h: 0.8 });
  rows.push({ key: "ev", name: t("Indikasi"), h: 0.45 });
  const x0 = r.shoe, x1 = r.td;
  // nama top formasi hanya bila cukup jauh dari label sebelumnya (KOTABATAK: 13 top dalam 800 ft); garisnya tetap semua
  const mkLabel: boolean[] = []; let lastMk = -1e9;
  (T.markers || []).forEach((m: any) => { const ok = m.kind === "casing" || m.md - lastMk >= (x1 - x0) * 0.03; mkLabel.push(ok); if (ok) lastMk = m.md; });
  // klien 19 Des: zona bertumpuk (KOTABATAK 4.100–5.700: collapse + loss + surge + diff + …) membuat track gelap dan
  // kurva tidak terbaca → opacity dibagi akar jumlah zona yang menumpuk di tengah zona itu; garis tepi tetap tegas.
  const over = zones.map((z) => { const m = (z.a + z.b) / 2; return Math.max(1, zones.filter((w) => w.a <= m && w.b >= m).length); });
  const zoneArea = (gi: number) => ({
    silent: true, data: zones.map((z, i) => [{ xAxis: z.a, itemStyle: { color: hex(z.color), opacity: (z.level === "WARNING" ? 0.32 : 0.2) / Math.sqrt(over[i]),   // klien 19 Des: arsir lebih mencolok + garis tepi
        borderColor: hex(z.color), borderWidth: z.level === "WARNING" ? 1.5 : 1, borderType: z.level === "WARNING" ? "solid" : "dashed" },
      label: gi === 0 ? { show: true, position: "insideTop", formatter: `${i + 1}`, color: hex(z.color), fontWeight: 700, fontSize: 11 } : { show: false } }, { xAxis: z.b }]),
  });
  const series: any[] = [];
  const extraY: { gi: number; name: string; color: string }[] = [];
  const line = (gi: number, name: string, data: any[], color: string, o: any = {}) => series.push({ name, type: "line", xAxisIndex: gi, yAxisIndex: gi, data, showSymbol: false, connectNulls: false, lineStyle: { width: 1.2, color }, itemStyle: { color }, ...o });
  const zip = (md: number[], v: any[]) => md.map((m, i) => [m, v[i]]);
  rows.forEach((row, gi) => {
    const first = series.length;
    if (row.key === "gr") {
      line(gi, "GR", zip(lg.md, lg.gr), "#2E7D32");   // klien 19 Des: GR hijau
      // klien 19 Des: tanpa garis kuning; sand = arsiran antara kurva GR dan garis batas (seperti band uncertainty)
      const cut = r.opt.sand_gr;
      line(gi, t("Sand GR<{p0}", { p0: cut }), zip(lg.md, lg.gr.map((v: any) => (v == null ? null : Math.min(v, cut)))), "#E3A21A",
        { lineStyle: { width: 0 }, areaStyle: { color: "#F2C14E", opacity: 0.5, origin: cut }, tooltip: { show: false }, z: 1,
          markLine: { symbol: "none", silent: true, data: [{ yAxis: cut, lineStyle: { color: "#C9A227", type: "dashed", width: 1 }, label: { formatter: `${cut}`, fontSize: 10, color: "#8A6D1B" } }] } });
    }
    if (row.key === "res") {
      // klien 19 Des: semua kurva resistivity (phase P… garis penuh, attenuation A… putus; warna per spasi 16→40 in)
      // supaya separasi / anisotropi terlihat; log lama (sebelum 19 Des) hanya punya satu kurva → upload ulang
      const RA = lg.res_all && Object.keys(lg.res_all).length > 1 ? lg.res_all : null;
      if (RA) Object.keys(RA).forEach((m) => {
        const sp = +(m.match(/(\d{2})/)?.[1] || 0), att = /^A/i.test(m);
        const col = sp >= 40 ? "#B3261E" : sp >= 34 ? "#E65100" : sp >= 28 ? "#1565C0" : sp >= 22 ? "#6A1B9A" : sp >= 16 ? "#00897B" : "#5B6775";
        line(gi, m, zip(lg.md, RA[m]), col, { lineStyle: { width: att ? 1 : 1.2, type: att ? [4, 2] : "solid", color: col } });
      });
      else line(gi, t("Resistivity {p0}", { p0: lg.res_curve }), zip(lg.md, lg.res), "#B3261E");
    }
    if (row.key === "cal") {
      line(gi, t("Caliper"), zip(lg.md, lg.cal), "#3A4552", { markLine: { symbol: "none", silent: true, data: [
        { yAxis: r.bit, lineStyle: { color: "#1B2430", type: "solid" }, label: { formatter: `bit ${r.bit}`, fontSize: 10 } },
        { yAxis: lg.ug_cut, lineStyle: { color: "#7E57C2", type: "dashed" }, label: { formatter: `<${n(lg.ug_cut, 1)}`, fontSize: 10, color: "#7E57C2" } },
        { yAxis: lg.wo_cut, lineStyle: { color: "#5B7A99", type: "dashed" }, label: { formatter: `>${n(lg.wo_cut, 1)}`, fontSize: 10, color: "#5B7A99" } }] },
        markArea: { silent: true, itemStyle: { color: "#D5DCE4", opacity: 0.6 }, data: (lg.invalid || []).map(([a, b]: number[]) => [{ xAxis: a, name: t("caliper invalid") }, { xAxis: b }]) } });
    }
    if (row.key === "pp") {
      if (hasPP) {
        line(gi, "PP", zip(T.md, T.pp), "#7C4DD8", { lineStyle: { width: 2.2, color: "#7C4DD8" } });
        line(gi, "FG", zip(T.md, T.fg), "#D63A40", { lineStyle: { width: 2.2, color: "#D63A40" } });
        if (T.sfg?.some((v: any) => v != null)) line(gi, "SFG", zip(T.md, T.sfg), "#8A6D3B", { lineStyle: { width: 2, type: "dashed", color: "#8A6D3B" } });
      }
      if (hasEcd) line(gi, t("ECD saat bor"), zip(dr.md, dr.ecd), "#E8710A", { lineStyle: { width: 1.8, color: "#E8710A" } });
      if (r.mw) line(gi, "MW", [[x0, r.mw], [x1, r.mw]], "#1F3B5B", { lineStyle: { width: 2.6, color: "#1F3B5B" } });
    }
    if (row.key === "ob") {
      const lim = r.opt.dp_limit;
      line(gi, t("Overbalance ΔP"), zip(T.md, T.dp), "#3E4A57", { lineStyle: { width: 1.4, color: "#3E4A57" }, areaStyle: { color: "#9AA5B1", opacity: 0.3, origin: "start" },
        markLine: { symbol: "none", silent: true, data: [{ yAxis: lim, lineStyle: { color: "#E8710A", type: "solid", width: 1.4 }, label: { formatter: `${ft(lim)} psi`, fontSize: 10, color: "#E8710A" } }] } });
      line(gi, t("ΔP > {p0} psi", { p0: ft(lim) }), zip(T.md, T.dp.map((v: any) => (v != null && v > lim ? v : null))), "#F2A93B",
        { lineStyle: { width: 0, color: "#F2A93B" }, areaStyle: { color: "#F2A93B", opacity: 0.85, origin: "start" }, connectNulls: false });
    }
    if (row.key === "pwe") {
      // klien 19 Des: ECD saat washdown casing pada flow 300 / 400 / 600 gpm (model annulus) dibanding PP / SFG / FG min
      if (hasPP) {
        line(gi, "FG", zip(T.md, T.fg), "#D63A40", { lineStyle: { width: 1.6, color: "#D63A40" } });
        if (T.sfg?.some((v: any) => v != null)) line(gi, "SFG", zip(T.md, T.sfg), "#8A6D3B", { lineStyle: { width: 1.4, type: "dashed", color: "#8A6D3B" } });
        line(gi, "PP", zip(T.md, T.pp), "#7C4DD8", { lineStyle: { width: 1.4, color: "#7C4DD8" } });
      }
      const PC = ["#00897B", "#3949AB", "#6D4C41"];
      (T.pump?.prof || []).forEach((pf: any, i: number) => line(gi, t("ECD washdown {p0} gpm", { p0: pf.q }), zip(T.pump.x, pf.ecd), PC[i % 3],
        { lineStyle: { width: 2, type: [6, 3], color: PC[i % 3] } }));
    }
    if (row.key === "sg") {   // klien 19 Des: surge / swab; tanpa batas (≥ cap) digambar di cap
      const cap = sg?.cap ?? 300, v = (x: any) => (x == null ? cap : Math.min(x, cap));
      if (po) series.push({ name: t("POOH aktual (puncak per stand)"), type: "scatter", xAxisIndex: gi, yAxisIndex: gi, symbolSize: (d: any) => (d[2] ? 8 : 4),
        itemStyle: { color: "#00838F" }, data: po.stands.filter((x: any) => x.peak != null).map((x: any) => ({ value: [x.md + x.ft / 2, Math.min(x.peak, cap), x.over], itemStyle: { color: x.over ? "#D63A40" : "#00838F" } })) });
      // klien 19 Des: kecepatan aktual RIH casing (puncak per joint) dibanding garis batas surge; segitiga = pompa jalan (washdown, tidak dinilai)
      if (rj) series.push({ name: t("RIH casing aktual (puncak per joint)"), type: "scatter", xAxisIndex: gi, yAxisIndex: gi, z: 5,
        symbol: (d: any) => (d[3] ? "triangle" : "circle"), symbolSize: (d: any) => (d[2] ? 9 : 5),
        itemStyle: { color: "#AD1457", borderColor: "#fff", borderWidth: 0.5 },
        data: rj.joints.filter((x: any) => x.peak != null).map((x: any) => ({ value: [x.md + x.ft / 2, Math.min(x.peak, cap), x.over, x.pump], itemStyle: { color: x.over ? "#D63A40" : "#AD1457" } })) });
      if (sg?.rih) line(gi, t("RIH casing {p0} maks (surge)", { p0: sg.casing || "" }), sg.md.map((m: number, i: number) => [m, v(sg.rih[i])]), "#AD1457", { lineStyle: { width: 1.8, color: "#AD1457" },
        markLine: { symbol: "none", silent: true, data: [
          { yAxis: r.opt.surge_adv_fpm, lineStyle: { color: "#E0A100", type: "dashed" }, label: { formatter: `${r.opt.surge_adv_fpm}`, fontSize: 10 } },
          { yAxis: r.opt.surge_warn_fpm, lineStyle: { color: "#D63A40", type: "dashed" }, label: { formatter: `${r.opt.surge_warn_fpm}`, fontSize: 10 } }] } });
      if (sg?.pooh) line(gi, t("POOH maks (swab)"), sg.md.map((m: number, i: number) => [m, v(sg.pooh[i])]), "#00838F", { lineStyle: { width: 1.4, color: "#00838F", type: "dashed" } });
    }
    if (row.key === "pw") {   // klien 19 Des: jendela pompa aman saat washdown casing, per posisi shoe casing
      const top = pwMax(pw), c = (x: any) => (x == null ? null : Math.min(x, top));
      const R = pw.rows.map((x: any) => (x.ecd_hi == null ? { md: x.md } : x));   // FG kosong = jendela tidak terdefinisi
      line(gi, t("Flow aman maks"), R.map((x: any) => [x.md, x.ecd_hi == null ? null : x.qmax == null ? 0 : c(x.qmax)]), "#2E7D32",
        { lineStyle: { width: 1.8, color: "#2E7D32" }, areaStyle: { color: "#43A047", opacity: 0.22, origin: "start" } });
      if (R.some((x: any) => x.qmin)) line(gi, t("Flow min (ECD ≥ SFG)"), R.map((x: any) => [x.md, c(x.qmin)]), "#8A6D3B", { lineStyle: { width: 1.2, type: "dashed", color: "#8A6D3B" } });
      if (pw.spp_limit && R.some((x: any) => x.q_lim != null))
        line(gi, t("Flow pada batas SPP rig {p0} psi", { p0: pw.spp_limit }), R.map((x: any) => [x.md, c(x.q_lim)]), "#D63A40", { lineStyle: { width: 1.4, type: "dashed", color: "#D63A40" } });
      if (pw.act?.length) series.push({ name: t("Washdown aktual (flow)"), type: "scatter", xAxisIndex: gi, yAxisIndex: gi, z: 5, symbolSize: 5,
        itemStyle: { color: "#1F3B5B", borderColor: "#fff", borderWidth: 0.5 },
        data: pw.act.map((x: any) => ({ value: [x.md, c(x.q)], itemStyle: { color: x.over ? "#D63A40" : x.risk ? "#E8710A" : "#1F3B5B" } })) });
    }
    if (row.key === "inc") {
      line(gi, t("Inklinasi"), zip(sv.md, sv.inc), "#1F3B5B", { lineStyle: { width: 1.6, color: "#1F3B5B" }, showSymbol: true, symbolSize: 3 });
      if (PL) line(gi, t("Inklinasi plan"), zip(PL.md, PL.inc), PLAN_C, { lineStyle: { width: 2.6, type: "dashed", color: PLAN_C }, z: 4 });
    }
    if (row.key === "rop") {
      line(gi, "ROP", zip(dr.md, dr.rop), "#5B7A99", { step: "middle", areaStyle: { color: "#5B7A99", opacity: 0.25 },
        markLine: { symbol: "none", silent: true, data: [{ yAxis: r.opt.slow_rop, lineStyle: { color: "#9AA5B1", type: "dashed" }, label: { formatter: `${r.opt.slow_rop}`, color: "#5B6775", fontSize: 10 } }] } });
    }
    if (row.key === "dls") {
      series.push({ name: "DLS", type: "bar", xAxisIndex: gi, yAxisIndex: gi, barWidth: 4, data: zip(sv.md, sv.dls).map(([m, v]) => ({ value: [m, v], itemStyle: { color: v >= r.opt.dls_warn ? "#D63A40" : v >= r.opt.dls_adv ? "#E0A100" : "#2E75B6" } })),
        markLine: { symbol: "none", silent: true, data: [{ yAxis: r.opt.dls_adv, lineStyle: { color: "#E0A100", type: "dashed" }, label: { formatter: `${r.opt.dls_adv}`, fontSize: 10 } }] } });
      if (sv.dls_smooth?.length) line(gi, t("DLS halus ({p0} ft)", { p0: r.opt.dls_smooth_ft }), zip(sv.t_md, sv.dls_smooth), "#1B2430", { smooth: true, lineStyle: { width: 1.6, color: "#1B2430" } });
      // plan digambar halus dengan jendela yang sama seperti DLS aktual halus: garis dibanding garis (klien 17 Des)
      if (PL) line(gi, t("DLS plan halus ({p0} ft)", { p0: r.opt.dls_smooth_ft }), zip(PL.md, PL.dls_smooth ?? PL.dls), PLAN_C, { smooth: true, lineStyle: { width: 2.4, type: "dashed", color: PLAN_C } });
      if (sv.tort?.length) { extraY.push({ gi, name: t("Tortuosity (°)"), color: "#6A1B9A" });
        const yi = rows.length + extraY.length - 1;
        series.push({ name: t("Tortuosity kumulatif (°)"), type: "line", xAxisIndex: gi, yAxisIndex: yi, data: zip(sv.t_md, sv.tort), showSymbol: false,
          lineStyle: { width: 2.6, color: "#6A1B9A" }, itemStyle: { color: "#6A1B9A" } });
        if (PL) series.push({ name: t("Tortuosity plan (°)"), type: "line", xAxisIndex: gi, yAxisIndex: yi, data: zip(PL.md, PL.tort), showSymbol: false,
          lineStyle: { width: 2.6, type: "dashed", color: "#EC407A" }, itemStyle: { color: "#EC407A" } }); }
    }
    if (row.key === "ev") {
      const col: Record<string, string> = { packoff: "#E07A10", torque: "#D63A7A", overpull: "#1E9E5A", tag: "#5B6775" };
      ["packoff", "torque", "overpull", "tag"].forEach((k, j) => {
        const ev = (T.events || []).filter((e: any) => e.detector === k && !e.filtered);
        if (ev.length) series.push({ name: t(ev[0].label), type: "scatter", xAxisIndex: gi, yAxisIndex: gi, symbolSize: (v: any) => (v[2] === "ADVISORY" ? 5 : 9), itemStyle: { color: col[k] },
          data: ev.map((e: any) => [e.md, j, e.level, e.time]) });
        const fl = showFlt ? (T.events || []).filter((e: any) => e.detector === k && e.filtered) : [];
        if (fl.length) series.push({ name: t("Pack-off disaring"), type: "scatter", xAxisIndex: gi, yAxisIndex: gi, symbol: "emptyCircle", symbolSize: 6,
          itemStyle: { color: col[k], opacity: 0.7 }, data: fl.map((e: any) => [e.md, j - 0.35, e.level, e.time, t(PO_WHY[e.filtered] || e.filtered)]) });
      });
    }
    if (series.length === first) line(gi, "", [], "#fff");
    series[first].markArea = series[first].markArea ? series[first].markArea : zoneArea(gi);
    // top formasi / casing point dari wellplan (kolom Comments), garis tipis di semua track, nama di track paling atas
    if ((T.markers || []).length) series.push({ type: "line", xAxisIndex: gi, yAxisIndex: gi, data: [], markLine: { symbol: "none", silent: true, data: T.markers.map((m: any, k: number) => ({ xAxis: m.md,
      // klien 19 Des: garis top formasi hitam & lebih tebal supaya jelas di atas arsir zona
      lineStyle: m.kind === "casing" ? { color: "#2E75B6", type: "dashed", width: 1.5 } : { color: "#111111", type: "solid", width: 1.3, opacity: 0.85 },
      label: gi === 0 && mkLabel[k] ? { show: true, formatter: m.name, position: "insideEndTop", fontSize: 9, fontWeight: 600, color: m.kind === "casing" ? "#2E75B6" : "#111111",
        backgroundColor: "rgba(255,255,255,0.75)", padding: [1, 2] } : { show: false } })) } });
    if (row.key === "cal") series.push({ type: "line", xAxisIndex: gi, yAxisIndex: gi, data: [], markArea: zoneArea(gi) });
  });
  // klien 19 Des: legend 3 baris menimpa track pertama & nama sumbu bertumpuk. Tinggi plot ikut jumlah track (±78 px per
  // satuan tinggi), ruang legend dari perkiraan lebar teks (lebar plot ±820 px).
  const names = [...new Set(series.map((x) => x.name).filter(Boolean))] as string[];
  const legRows = Math.max(1, Math.ceil(names.reduce((a, nm) => a + nm.length * 5.6 + 34, 0) / (size ? size.w - 110 : 820)));
  const top0 = 10 + legRows * 20, bottom = 40, gap = 12;
  // klien 19 Des: ekspor PDF / PowerPoint digambar ulang dengan proporsi lebar (size) supaya plot mengisi kotaknya
  const unit = size ? Math.max(40, (size.h - top0 - bottom - gap * (rows.length - 1)) / rows.reduce((a, x) => a + x.h, 0)) : 78;
  let y = top0;
  const grids = rows.map((x) => { const g = { left: 76, right: 46, top: y, height: x.h * unit }; y += x.h * unit + gap; return g; });
  return {
    _h: Math.max(TRK_H, Math.round(y - gap + bottom)),
    animation: false, legend: { top: 0, data: names, textStyle: { fontSize: 10 }, itemWidth: 14, itemGap: 8,
      // klien 19 Des: saat running casing yang dilihat block speed casing → POOH BHA (titik & batas swab) disembunyikan
      // bawaan; klik legend untuk memunculkan; pilihan legend ikut "Simpan peta"
      selected: { ...(rj ? { [t("POOH aktual (puncak per stand)")]: false, [t("POOH maks (swab)")]: false } : {}), ...(leg || {}) } },
    tooltip: { ...TIP, trigger: "axis", axisPointer: { type: "line" }, valueFormatter: (v: any) => (v == null ? "—" : typeof v === "number" ? n(v, 1) : v) },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: grids,
    // track Indikasi kosong tanpa keterangan dikira plot yang gagal tampil (klien 11 Des)
    graphic: (T.events || []).some((e: any) => !e.filtered || showFlt) ? [] : [{ type: "text", left: "center", top: grids[grids.length - 1].top + grids[grids.length - 1].height / 2 - 6, silent: true,
      style: { text: t("Tidak ada indikasi pack-off / torque / overpull / tag di interval ini"), fontSize: 11, fill: "#5B6775" } }],
    xAxis: rows.map((_, gi) => ({ type: "value", gridIndex: gi, min: x0, max: x1, ...AX, axisLabel: { ...AX.axisLabel, show: gi === rows.length - 1, formatter: (v: number) => ft(v) },
      name: gi === rows.length - 1 ? t("Measured depth (ft MD)") : "", nameLocation: "middle", nameGap: 22 })),
    yAxis: rows.map((row, gi) => row.key === "ev"
      ? { type: "value", gridIndex: gi, name: row.name, nameLocation: "middle", nameGap: 40, min: -0.5, max: 3.5, ...AX, axisLabel: { show: false }, axisTick: { show: false }, splitLine: { show: false } }
      : row.key === "res" ? { type: "log", gridIndex: gi, name: row.name, nameLocation: "middle", nameGap: 40, ...AX,
          ...resRange([...(lg?.res || []), ...Object.values(lg?.res_all || {}).flat()]) }
      : row.key === "inc" ? { type: "value", gridIndex: gi, name: row.name, nameLocation: "middle", nameGap: 40, ...AX, splitNumber: 2, ...incRange(sv.inc) }
      : row.key === "sg" ? { type: "value", gridIndex: gi, name: row.name, nameLocation: "middle", nameGap: 40, ...AX, min: 0, max: sg?.cap ?? 300, splitNumber: 3 }
      : row.key === "pw" ? { type: "value", gridIndex: gi, name: row.name, nameLocation: "middle", nameGap: 40, ...AX, min: 0, max: pwMax(pw), splitNumber: 3 }
      // klien 16 Des: ROP 0–600 ft/jam tetap (nilai di atasnya terpotong, lihat tooltip)
      : { type: "value", gridIndex: gi, name: row.name, nameLocation: "middle", nameGap: 40, scale: !["rop", "dls", "ob"].includes(row.key), min: ["rop", "dls", "ob"].includes(row.key) ? 0 : undefined,
          max: row.key === "rop" ? 600 : row.key === "pwe" ? ppMax(T) : undefined, ...AX, splitNumber: 3 }).map((a: any, gi: number) => fitName(a, grids[gi].height)).concat(extraY.map((e) => ({ type: "value", gridIndex: e.gi, position: "right", name: e.name, nameLocation: "middle", nameGap: 30,
          min: 0, ...AX, axisLabel: { ...AX.axisLabel, color: e.color, fontSize: 9 }, nameTextStyle: { color: e.color, fontSize: 10 }, splitLine: { show: false }, splitNumber: 2 }) as any)),
    series,
  };
}

/** klien 20 Des: nama sumbu track (mis. "Overbalance (psi)", "Washdown ECD (ppg)") lebih panjang dari tinggi track → saling
 *  bertabrakan. Satuan dipindah ke baris kedua dan ukuran huruf dikecilkan sampai baris terpanjang muat di tinggi track. */
function fitName(a: any, h: number) {
  const nm = String(a.name || ""), i = nm.lastIndexOf(" (") > 0 ? nm.lastIndexOf(" (") : nm.lastIndexOf(" ");   // "DLS °/100ft" → 2 baris
  const lines = i > 0 ? [nm.slice(0, i), nm.slice(i + 1)] : [nm];
  const longest = Math.max(...lines.map((l) => l.length));
  const fs = Math.max(7, Math.min(11, Math.floor((h - 6) / (longest * 0.6))));
  return { ...a, name: lines.join("\n"), nameGap: lines.length > 1 ? 46 : 42,
    nameTextStyle: { ...(a.nameTextStyle || {}), fontSize: fs, lineHeight: fs + 2 } };
}

/** klien 19 Des: ECD washdown 600 gpm (±17 ppg) jangan menekan skala ppg → maks = FG / ECD bor tertinggi + 2 ppg (garis di atasnya terpotong) */
function ppMax(T: any): number | undefined {
  const v = [...(T.fg || []), ...(T.sfg || []), ...(T.drill?.ecd || [])].filter((x: any) => x != null);
  return T.pump?.prof?.length && v.length ? Math.ceil(Math.max(...v) + 2) : undefined;
}

/** sumbu flow track jendela pompa: flow aktual / batas SPP / flow aman (hanya bila FG ada) + 20 %, dibulatkan 100 gpm */
function pwMax(pw: any): number {
  const fg = pw.rows.filter((x: any) => x.ecd_hi != null);
  const v = [...(pw.act || []).map((x: any) => x.q), ...fg.map((x: any) => x.q_lim), ...fg.map((x: any) => x.qmax)].filter((x: any) => x != null);
  return Math.max(300, Math.ceil((Math.max(...v, 0) * 1.2) / 100) * 100);
}

/* ------------------------------------------------------------------ PowerPoint 1 slide */

async function buildPptx(a: { heading: string; logo: string | null; sub: string; facts: string[]; team: string; sch: echarts.ECharts; trk: string; zones: Zone[]; notes: Notes; file: string }) {
  const { default: PptxGenJS } = await import("pptxgenjs");
  const pres = new PptxGenJS();
  pres.layout = "LAYOUT_WIDE";
  const s = pres.addSlide();
  const NAVY = "1F3B5B", TXT = "333333", MUTED = "6B7480", BORDER = "B8C0CA";
  const TB = { fontFace: "Calibri", margin: 0.04 } as const;
  const img = (c: echarts.ECharts) => c.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#FFFFFF" });
  s.addText(a.heading, { ...TB, x: 0.4, y: 0.15, w: 11.2, h: 0.4, fontSize: 18, bold: true, color: NAVY });
  if (a.sub) s.addText(a.sub, { ...TB, x: 0.4, y: 0.52, w: 11, h: 0.22, fontSize: 10, bold: true, color: TXT });
  if (a.logo) s.addImage({ data: a.logo, x: 11.35, y: 0.1, w: 1.6, h: 0.55, sizing: { type: "contain", w: 1.6, h: 0.55 } });
  if (a.team) s.addText(a.team, { ...TB, x: a.logo ? 9.6 : 11.6, y: 0.25, w: 1.6, h: 0.4, fontSize: 9, bold: true, color: TXT, align: "right" });
  // klien 19 Des: skema sumur kecil (hanya visual), plot track & alert yang utama
  s.addShape(pres.ShapeType.rect, { x: 0.4, y: 0.8, w: 2.85, h: 2.85, line: { color: BORDER, width: 0.75 }, fill: { color: "FFFFFF" } });
  s.addText("Well Schematic", { ...TB, x: 0.45, y: 0.82, w: 2.5, h: 0.25, fontSize: 10, bold: true, color: TXT });
  s.addImage({ data: img(a.sch), x: 0.45, y: 1.07, w: 2.75, h: 2.55, sizing: { type: "contain", w: 2.75, h: 2.55 } });
  // track
  s.addImage({ data: a.trk, x: 3.45, y: 0.75, w: 9.5, h: 4.9, sizing: { type: "contain", w: 9.5, h: 4.9 } });
  // ringkasan alert di slide peta
  const ns = a.zones.length, nz = ns > 10 ? 9 : 10;     // dua kolom × 5 baris (klien 19 Des)
  s.addShape(pres.ShapeType.rect, { x: 3.45, y: 5.7, w: 9.5, h: 1.55, line: { color: BORDER, width: 0.75 }, fill: { color: "FFFFFF" } });
  s.addText(`${ns} alert`, { ...TB, x: 3.5, y: 5.72, w: 3, h: 0.25, fontSize: 11, bold: true, color: NAVY });
  const item = (z: Zone, i: number) => ({ text: `${i + 1}. ${z.level === "WARNING" ? "▲" : "△"} ${z.title} — ${z.a.toLocaleString("en-US")}–${z.b.toLocaleString("en-US")}'`, options: { fontSize: 8.5, color: z.color, bold: z.level === "WARNING", breakLine: true } });
  const more = ns > nz ? [{ text: `… +${ns - nz} (see table)`, options: { fontSize: 8, color: MUTED } }] : [];
  [a.zones.slice(0, 5).map((z, i) => item(z, i)), [...a.zones.slice(5, nz).map((z, i) => item(z, i + 5)), ...more]].forEach((col, k) => {
    if (col.length) s.addText(col, { ...TB, x: 3.5 + k * 4.7, y: 5.97, w: 4.6, h: 1.25, valign: "top", paraSpaceAfter: 0 });
  });
  // catatan kiri bawah
  const nb = (v: string) => (v && v.trim() ? v.trim() : "Type here...");
  s.addText([
    { text: "Wiper trip & conditioning before casing", options: { bold: true, fontSize: 11, color: NAVY, breakLine: true } },
    { text: "Tight spot / overpull: ", options: { bold: true, fontSize: 8.5, color: TXT } }, { text: nb(a.notes.tight_spot), options: { fontSize: 8.5, color: TXT, breakLine: true } },
    { text: "Mud conditioning: ", options: { bold: true, fontSize: 8.5, color: TXT } }, { text: nb(a.notes.mud), options: { fontSize: 8.5, color: TXT, italic: true } },
  ], { ...TB, x: 0.4, y: 3.75, w: 2.85, h: 1.6, valign: "top", line: { color: BORDER, width: 0.75 } });
  s.addText([
    { text: "Recommended break circulation depth", options: { bold: true, fontSize: 11, color: NAVY, breakLine: true } },
    ...nb(a.notes.break_circ).split("\n").filter(Boolean).map((l) => ({ text: l, options: { bullet: true, fontSize: 8.5, color: TXT, italic: true, breakLine: true } })),
  ], { ...TB, x: 0.4, y: 5.45, w: 2.85, h: 1.8, valign: "top", line: { color: BORDER, width: 0.75 } });
  if (a.facts.length) s.addText(a.facts.join("  ·  "), { ...TB, x: 0.4, y: 7.27, w: 9.6, h: 0.2, fontSize: 7, color: TXT, fit: "shrink" });
  s.addText(`Paningal · ${new Date().toLocaleString("id-ID", { timeZone: "Asia/Jakarta" })} WIB`, { ...TB, x: 10.1, y: 7.28, w: 2.85, h: 0.18, fontSize: 7, color: MUTED, align: "right" });
  if (a.zones.length) {
    const hdr = ["#", "Level", "Alert", "Interval (ft MD)", "Evidence", "Recommendation"].map((h) => ({ text: h, options: { bold: true, color: "FFFFFF", fill: { color: NAVY }, fontSize: 9 } }));
    const rows = a.zones.map((z, i) => [
      { text: String(i + 1), options: { bold: true, color: z.color } },
      { text: z.level, options: { bold: true, color: z.level === "WARNING" ? "D63A40" : "8A6500" } },
      { text: z.title, options: { bold: true, color: z.color } },
      { text: `${z.a.toLocaleString("en-US")}–${z.b.toLocaleString("en-US")}` },
      { text: z.desc || "" }, { text: z.rec || "" },
    ]);
    const s2 = pres.addSlide();
    s2.addText(`${a.heading} — alerts & recommendations`, { ...TB, x: 0.4, y: 0.2, w: 12.5, h: 0.45, fontSize: 18, bold: true, color: NAVY });
    s2.addTable([hdr, ...rows] as any, { x: 0.4, y: 0.75, w: 12.5, colW: [0.35, 0.85, 2.0, 1.25, 3.4, 4.65], fontFace: "Calibri", fontSize: 8.5, color: TXT,
      border: { type: "solid", pt: 0.5, color: BORDER }, valign: "top", autoPage: true, autoPageRepeatHeader: true, autoPageSlideStartY: 0.6, newSlideStartY: 0.6 } as any);
  }
  await pres.writeFile({ fileName: `${a.file.replace(/[^\w.-]+/g, "_")}.pptx` });
}
