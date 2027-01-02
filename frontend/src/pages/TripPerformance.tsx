import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { ft, n, toLocalInput, wib } from "../lib/fmt";
import { EChart, Err, grad, Kpi, WellSelect, type PngTable } from "../components/ui";
import { lang, t } from "../lib/i18n";
import { TallyEditor } from "../components/Tally";

/** Palet panel (klien 13 Des: Trip Performance dibuat eye catching seperti Live Monitor / ECD Forecast). */
const LIGHT = { dark: false, page: "linear-gradient(160deg, #E6F0FC 0%, #F7FAFD 45%, #FDF0E1 100%)", card: "rgba(255,255,255,0.78)", plot: ["rgba(47,111,209,0.13)", "rgba(47,111,209,0.02)"], bg: "#FFFFFF", panel: "#FFFFFF", grid: "#EEF1F5", line: "#D5DCE4", text: "#1B2430", muted: "#5B6775", empty: "#F7F9FB",
  TIH: "#2F6FD1", TOH: "#E07A10", AM: "#5AA9E6", PM: "#1F3A93", target: "#E4572E", shoe: "#8A94A3", open: "rgba(224,122,16,0.06)",
  red: "#C0362C", inc: "#1F2933", jar: "#8A4B00", pump: "#AAB4C0", nopump: "#1E9E5A" };
const DARK: typeof LIGHT = { dark: true, page: "linear-gradient(160deg, #0B1017 0%, #12273C 55%, #1D2433 100%)", card: "rgba(16,26,37,0.72)", plot: ["rgba(90,162,255,0.16)", "rgba(90,162,255,0.02)"], bg: "#0E141B", panel: "#141D26", grid: "#1C2732", line: "#33414F", text: "#D6E0EA", muted: "#8594A3", empty: "#111A22",
  TIH: "#35D0E6", TOH: "#FF9A3C", AM: "#FFD166", PM: "#5AA2FF", target: "#FF5D63", shoe: "#8FA0B2", open: "rgba(255,154,60,0.07)",
  red: "#FF5D63", inc: "#F4F7FA", jar: "#FFD166", pump: "#8594A3", nopump: "#4ADE80" };
type Pal = typeof LIGHT;
const PalCtx = createContext<Pal>(LIGHT);
const THEME_KEY = "ecd_trip_theme";
/** EChart dengan area gambar bergradasi mengikuti palet panel. */
function Chart(p: Parameters<typeof EChart>[0]) {
  const { plot } = useContext(PalCtx);
  const option = useMemo(() => {
    const g = (x: any) => ({ ...x, show: true, borderWidth: 0, backgroundColor: grad(plot[0], plot[1]) });
    return p.option?.grid ? { ...p.option, grid: Array.isArray(p.option.grid) ? p.option.grid.map(g) : g(p.option.grid) } : p.option;
  }, [p.option, plot]);
  return <EChart {...p} option={option} />;
}
const axOf = (P: Pal) => ({ axisLine: { lineStyle: { color: P.line } }, axisTick: { lineStyle: { color: P.line } }, axisLabel: { color: P.muted, fontSize: 11 },
  splitLine: { lineStyle: { color: P.grid } }, nameTextStyle: { color: P.muted, fontSize: 11 } });
const tipOf = (P: Pal) => ({ trigger: "axis", confine: true, backgroundColor: P.dark ? "#16202B" : "#FFFFFF", borderColor: P.line, textStyle: { color: P.text, fontSize: 12 }, axisPointer: { type: "line", lineStyle: { color: P.muted } } });
const fade = (c: string, a: string) => ({ type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: c + a }, { offset: 1, color: c + "00" }] });
const cap1 = (w: string) => w[0].toUpperCase() + w.slice(1);

/** Satu garis per trip (dipisah null): trip berulang di kedalaman yang sama tidak tersambung zig-zag. */
function perTrip(rows: any[], pt: (s: any) => any[]) {
  const by = new Map<number, any[]>();
  rows.forEach((s) => { const g = by.get(s.trip); if (g) g.push(s); else by.set(s.trip, [s]); });
  return [...by.values()].flatMap((g) => [...[...g].sort((a, b) => a.md - b.md).map(pt), [null, null]]);
}
/** Median bergerak 5 stand (2 sebelum, 2 sesudah) dalam satu trip. */
function med5(rows: any[], val: (s: any) => number | null) {
  const out: any[] = []; const by = new Map<number, any[]>();
  rows.filter((s) => val(s) != null).forEach((s) => { const g = by.get(s.trip); if (g) g.push(s); else by.set(s.trip, [s]); });
  by.forEach((g) => {
    g.sort((a, b) => a.md - b.md);
    g.forEach((s, i) => { const w = g.slice(Math.max(0, i - 2), i + 3).map((x) => val(x) as number).sort((a, b) => a - b); out.push([w[Math.floor(w.length / 2)], s.md]); });
    out.push([null, null]);
  });
  return out;
}

const DIR_COLOR: Record<string, string> = { TIH: "#2F6FD1", TOH: "#E07A10" };
const DIR_LABEL: Record<string, string> = { TIH: t("Trip in (TIH)"), TOH: t("Trip out (TOH)") };
const LOC_LABEL: Record<string, string> = { all: t("Semua"), cased: t("Cased hole"), open: t("Open hole") };
const UNIT_WORD: Record<string, string> = { stand: "stand", joint: "joint" };

// warna kotak selisih: lebih baik = hijau, lebih buruk ≤ 10% = kuning, lebih buruk > 10% = merah
function vsColor(pct: number | null | undefined, higherBetter: boolean, dark = false) {
  if (pct == null) return dark ? { bg: "#1C2732", fg: "#D6E0EA" } : { bg: "#F3F5F8", fg: "#3A4552" };
  const worse = higherBetter ? -pct : pct;
  if (dark) return worse <= 0 ? { bg: "#12372A", fg: "#4ADE80" } : worse <= 10 ? { bg: "#3A2F12", fg: "#FFD166" } : { bg: "#421E22", fg: "#FF8086" };
  if (worse <= 0) return { bg: "#DFF3E4", fg: "#1A7F37" };
  if (worse <= 10) return { bg: "#FFF4D6", fg: "#9A6700" };
  return { bg: "#FDE2E1", fg: "#C0362C" };
}

function histogram(vals: number[], bins = 20, cap?: number) {
  const v = vals.filter((x) => x != null && isFinite(x)).map((x) => (cap ? Math.min(x, cap) : x));
  if (!v.length) return { x: [] as string[], y: [] as number[] };
  const lo = Math.min(...v), hi = Math.max(...v);
  const w = (hi - lo) / bins || 1;
  const y = new Array(bins).fill(0);
  v.forEach((x) => { y[Math.min(bins - 1, Math.floor((x - lo) / w))]++; });
  return { x: y.map((_, i) => n(lo + (i + 0.5) * w, 1)), y };
}

/** Kotak target format SLB (klien 10 Des): kode acuan (Rig_Section_P75), Median, "Comparison to Rig's P75".
 *  Rincian acuan (rig, sumur, ukuran lubang, n) di tooltip. */
function TargetBox({ med, target, source, pct, higherBetter, kind, onSet, mode, rigLabel, isRig, isSection }: any) {
  const P = useContext(PalCtx), c = vsColor(pct, higherBetter, P.dark);
  const who = isRig ? "Rig" : "Well";
  const code = source === "manual" ? t("Target manual") : source === "rig" ? `${who}${isSection ? "_Section" : ""}_${kind}` : `Period_${kind}`;
  const cmp = source === "manual" ? t("Dibanding target manual") : source === "rig"
    ? (isRig ? t("Dibanding {p0} rig", { p0: kind }) : t("Dibanding {p0} sumur", { p0: kind })) : t("Dibanding {p0} periode ini", { p0: kind });
  const tip = source === "rig" ? rigLabel : source === "manual" ? t("Target manual (Atur target)") : t("{p0} dari data periode yang sedang dilihat", { p0: kind });
  const missing = source === "period" && mode !== "period"
    ? (mode === "rig" ? t("Acuan rig belum cukup data (min 30)") : t("Target manual belum diisi")) : null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8, minWidth: 130 }}>
      <div title={tip} style={{ border: `1px solid ${P.line}`, borderRadius: 8, padding: "6px 8px", textAlign: "center" }}>
        <div className="mono" style={{ fontSize: 18 }}>{target == null ? "—" : n(target)}</div>
        <div className="muted small">{code}</div>
        {missing && <div className="small" style={{ color: "var(--warn, #B26B00)", marginTop: 4 }}>{missing}
          {mode === "manual" && onSet && <>{" · "}<a href="#" onClick={(e) => { e.preventDefault(); onSet(); }}>{t("Atur target")}</a></>}</div>}
      </div>
      <div style={{ textAlign: "center" }}>
        <div className="mono" style={{ fontSize: 30, fontWeight: 700 }}>{med == null ? "—" : n(med)}</div>
        <div className="muted small">{t("Median")}</div>
      </div>
      <div style={{ background: c.bg, color: c.fg, borderRadius: 8, padding: "6px 8px", textAlign: "center" }}>
        <div className="small">{cmp}</div>
        <div className="mono" style={{ fontSize: 22, fontWeight: 600 }}>{pct == null ? "—" : `${pct > 0 ? "+" : ""}${n(pct, 0)}%`}</div>
      </div>
    </div>
  );
}

function KpiRow({ title, unit, hist, chart, box }: any) {
  const P = useContext(PalCtx);
  return (
    <div style={{ background: P.card, border: `1px solid ${P.dark ? "#22303D" : "var(--border)"}`, borderRadius: 10, padding: 12, marginBottom: 10 }}>
      <div className="trip-row">
        <div><h3 style={{ margin: "0 0 4px" }}>{title}</h3>{hist}</div>
        <div><h3 style={{ margin: "0 0 4px" }}>{title}{" "}{t("vs measured depth")}{" "}<span className="muted small">({unit})</span></h3>{chart}</div>
        {box}
      </div>
    </div>
  );
}

function TargetEditor({ onSaved }: { onSaved: () => void }) {
  const { can } = useApp();
  const { data, err, reload } = useFetch<any>(() => api.get("/trip-targets"), []);
  const [v, setV] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { if (data) setV(JSON.parse(JSON.stringify(data.value))); }, [data]);
  if (!v) return <Err e={err} />;
  const set = (u: string, l: string, k: string, x: string) => setV({ ...v, [u]: { ...v[u], [l]: { ...v[u][l], [k]: x === "" ? null : x } } });
  const edit = can("threshold_edit");
  const save = async () => {
    try { await api.put("/trip-targets", { value: v }); setMsg(t("Target tersimpan.")); reload(); onSaved(); }
    catch (e: any) { setMsg(e.message || String(e)); }
  };
  const cell = (u: string, l: string, k: string) => (
    <td><input type="number" step="0.1" style={{ width: 80 }} disabled={!edit} value={v[u][l][k] ?? ""} placeholder={t("dari data")}
      onChange={(e) => set(u, l, k, e.target.value)} /></td>);
  return (
    <div>
      <table>
        <thead><tr><th>{t("Mode")}</th><th>{t("Lokasi")}</th><th>{t("Stand/joint per jam (P75)")}</th><th>{t("In-slip (mnt, P25)")}</th><th>{t("Moving time (mnt, P25)")}</th></tr></thead>
        <tbody>{["stand", "joint"].flatMap((u) => ["cased", "open"].map((l) => (
          <tr key={u + l}><td>{u === "stand" ? t("Stand DP/BHA (double)") : t("Single joint (casing / lay down DP, tubing)")}</td><td>{LOC_LABEL[l]}</td>{cell(u, l, "jph")}{cell(u, l, "in_min")}{cell(u, l, "move_min")}</tr>)))}
        </tbody>
      </table>
      <div className="row" style={{ gap: 12, marginTop: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
        <label className="f">{t("Target gross trip speed (ft/jam)")}
          <input type="number" step="1" disabled={!edit} value={v.gross_ft_h ?? ""} onChange={(e) => setV({ ...v, gross_ft_h: e.target.value === "" ? null : e.target.value })} /></label>
        <label className="f" title={t("Hookload vs depth: garis slack-off belok dan angka merah bila drag (slack-off − min) ≥ nilai ini")}>{t("Batas drag / set-down (klb)")}
          <input type="number" step="0.5" style={{ width: 90 }} disabled={!edit} value={v.drag_klb ?? ""} onChange={(e) => setV({ ...v, drag_klb: e.target.value === "" ? null : e.target.value })} /></label>
        <label className="f" title={t("Hookload vs depth: garis pick-up belok dan angka merah bila overpull (max − pick-up) ≥ nilai ini")}>{t("Batas overpull (klb)")}
          <input type="number" step="0.5" style={{ width: 90 }} disabled={!edit} value={v.overpull_klb ?? ""} onChange={(e) => setV({ ...v, overpull_klb: e.target.value === "" ? null : e.target.value })} /></label>
        {edit && <button className="pri" onClick={save}>{t("Simpan target")}</button>}
        <span className="muted small">{t("Kosong = dibandingkan dengan P75 / P25 data periode yang dipilih. Filter Semua: target cased dan open digabung berbobot jumlah stand.")}{" "}{data?.updated_by ? t("Terakhir diubah {p0}, {p1}.", { p0: data.updated_by, p1: wib(data.updated_at, true) }) : ""}</span>
      </div>
      {msg && <div className="muted small" style={{ marginTop: 6 }}>{msg}</div>}
    </div>
  );
}

// klien 22 Des: catatan interpretasi & peringatan dibuat backend dalam bahasa Indonesia → ikut diterjemahkan saat EN
// (teks tetap = kunci kamus; teks berangka dicocokkan pola lalu diisi ulang lewat placeholder)
const SRV_RX: [RegExp, string][] = [
  [/^Resolusi data ±(\d+) detik\/sampel: terlalu kasar untuk waktu slips \(satu sambungan ±1–3 menit\)\. Perlu data ≤ (\d+) detik\.$/,
    "Resolusi data ±{p0} detik/sampel: terlalu kasar untuk waktu slips (satu sambungan ±1–3 menit). Perlu data ≤ {p1} detik."],
  [/^Resolusi data ±(\d+) detik\/sampel: waktu slips berketelitian ±(\d+) detik\.$/, "Resolusi data ±{p0} detik/sampel: waktu slips berketelitian ±{p1} detik."],
  [/^Terdeteksi (\d+) tarikan ±20–44 ft \(single joint, mis\. lay down \/ pick up DP\) yang tidak dihitung sebagai stand\. Pilih String: Joint \(single\) untuk menghitung trip tersebut\.$/,
    "Terdeteksi {p0} tarikan ±20–44 ft (single joint, mis. lay down / pick up DP) yang tidak dihitung sebagai stand. Pilih String: Joint (single) untuk menghitung trip tersebut."],
  [/^Trip single joint juga terdeteksi \(tidak masuk hitungan stand\): (.*)\. Klik 'Lihat trip single' atau persempit rentang waktu ke trip tersebut\.$/,
    "Trip single joint juga terdeteksi (tidak masuk hitungan stand): {p0}. Klik 'Lihat trip single' atau persempit rentang waktu ke trip tersebut."],
];
function srvText(s: string): string {
  for (const [re, key] of SRV_RX) {
    const m = s.match(re);
    if (m) return t(key, Object.fromEntries(m.slice(1).map((v, i) => [`p${i}`, lang === "en" ? v.replace(/ dan (\d+) lainnya$/, " and $1 more") : v])));
  }
  return t(s);
}

const TRACK_H = 620;
const depthYof = (P: Pal) => (lo: number, hi: number) => ({ type: "value", inverse: true, min: lo, max: hi, ...axOf(P), name: t("MD (ft)"), nameLocation: "start",
  axisLabel: { ...axOf(P).axisLabel, formatter: (v: number) => ft(v) } });

/** Klien 20 Des: hookload vs depth per trip (data time-based → per stand). Hanya sampel saat pipa bergerak searah trip.
 *  Klien 24 Des: pick-up / slack-off per stand dibaca saat block berjalan 6–20 ft; garis = median bergulir 5 stand (tidak
 *  lagi belok ke max / min, supaya halus seperti Excel manual), overpull / drag = titik merah dengan angka.
 *  Kurva acuan T&D (Excel SLB / Halliburton / WellPlan, diupload per sumur) digambar putus-putus, dengan offset kalibrasi.
 *  TOH: median pick-up (median bergulir 5 stand) + max per stand → overpull = max − median.
 *  TIH: median slack-off + min per stand → set-down (drag lokal) = median − min. */
// klien 20 Des: garis slack-off / pick-up belok bila set-down / overpull ≥ batas (bawaan 5 klb ±2× noise per stand;
// diatur di Atur target, masing-masing drag dan overpull)
const TND_OPS = ["TOH", "TIH", "ROB"] as const;
const tndAt = (pts: number[][], md: number) => {
  if (!pts.length || md < pts[0][0] || md > pts[pts.length - 1][0]) return null;
  for (let i = 1; i < pts.length; i++) if (pts[i][0] >= md) { const [a, va] = pts[i - 1], [b, vb] = pts[i]; return b === a ? vb : va + (vb - va) * (md - a) / (b - a); }
  return pts[pts.length - 1][1];
};

function HookDepth({ wellId, stands, trips, top, shoe, shoeLabel, dots, block, lim, canEdit, rot = [] }: { wellId: number; stands: any[]; trips: any[]; rot?: any[]; top: any[]; shoe: number | null; shoeLabel: string; dots: boolean; block?: number | null; lim: { TIH: number; TOH: number }; canEdit: boolean }) {
  const P = useContext(PalCtx), AX = axOf(P), TIP = tipOf(P), depthY = depthYof(P);
  const tr = trips.filter((x: any) => x.trip != null);
  const [sel, setSel] = useState<string>(() => (tr.length === 1 ? String(tr[0].trip) : "all"));
  const pick = (x: any) => sel === "all" || String(x.trip) === sel;
  // klien 20 Des: stand di luar trip (trip −1, mis. pick-up single) tidak punya median pembanding → tidak digambar
  const st = stands.filter((x: any) => x.hk_mv != null && x.trip != null && x.trip >= 0 && pick(x));
  const hm = (iso: string) => wib(iso);
  const mds = st.map((x: any) => x.md);
  const lo0 = mds.length ? Math.max(0, Math.floor((Math.min(...mds) - 100) / 100) * 100) : 0;
  const hi0 = mds.length ? Math.ceil((Math.max(...mds) + 100) / 100) * 100 : 1000;
  const shoeMark = shoe ? { symbol: "none", silent: true, data: [{ yAxis: shoe, lineStyle: { color: P.shoe, type: "dashed" }, label: { formatter: `${shoeLabel} ${ft(shoe)}`, position: "insideStartTop", color: P.muted, fontSize: 10 } }] } : undefined;
  // klien 24 Des: acuan T&D dari Excel; "auto" = acuan terbaru yang rentang kedalamannya mencakup trip ini
  const tq = useFetch<any>(() => api.get(`/wells/${wellId}/tnd`), [wellId]);
  const all: any[] = tq.data?.items || [];
  const refs = all.filter((r: any) => r.fmt !== "paningal");
  // klien 25 Des: garis trip Paningal tersimpan = road map trip berikutnya (bawaan: tersimpan terakhir, arah sama, sebelum trip ini)
  const tripRefs = all.filter((r: any) => r.fmt === "paningal").sort((a: any, b: any) => String(b.meta?.start).localeCompare(String(a.meta?.start)));
  const [refSel, setRefSel] = useState("auto");
  const [trSel, setTrSel] = useState("auto");
  const ref = refSel === "auto" ? refs.find((r: any) => (r.meta?.md_max ?? 0) >= lo0 && (r.meta?.md_min ?? 0) <= hi0) : refs.find((r: any) => String(r.id) === refSel);
  // klien 28 Des ("kok ga sama plotnya dg excel"): rentang kedalaman "Seluruh section" = rentang data drilling Excel + trip
  const [rng, setRng] = useState<"trip" | "section">("trip");
  // klien 2 Jan (Excel "12.25inHS_Motor8_TnD"): garis melengkung seperti "smoothed line" Excel (lengkung antar titik stand)
  const [lineMode, setLineMode] = useState<"smooth" | "stand">("smooth");
  const secMd: number[] = ref ? (ref.curves || []).filter((c: any) => c.kind === "drill").flatMap((c: any) => c.pts.map((p: number[]) => p[0])) : [];
  const sec = rng === "section" && secMd.length > 0;
  const lo = sec ? Math.max(0, Math.floor((Math.min(...secMd, ...mds) - 300) / 100) * 100) : lo0;
  const hi = sec ? Math.ceil((Math.max(...secMd, ...mds) + 100) / 100) * 100 : hi0;
  const [off, setOff] = useState<Record<string, string>>({});
  const [tmsg, setTmsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setOff(ref ? Object.fromEntries(TND_OPS.map((k) => [k, String(ref.offsets?.[k] ?? 0)])) : {}); }, [ref?.id, ref?.offsets?.TOH, ref?.offsets?.TIH, ref?.offsets?.ROB]); // eslint-disable-line react-hooks/exhaustive-deps
  const offv = (op: string) => { const v = parseFloat(String(off[op] ?? "").replace(",", ".")); return Number.isFinite(v) ? v : (ref?.offsets?.[op] ?? 0); };
  const upload = async (fl: FileList | null) => {
    if (!fl?.length) return;
    setTmsg(null); setBusy(true);
    try { const fd = new FormData(); fd.append("file", fl[0]); const r = await api.form(`/wells/${wellId}/tnd`, fd); tq.reload(); setRefSel(String(r.id)); }
    catch (e: any) { setTmsg(e.message); }
    setBusy(false);
  };
  const saveOff = async () => {
    if (!ref) return;
    setTmsg(null);
    try { await api.put(`/wells/${wellId}/tnd/${ref.id}`, { offsets: Object.fromEntries(TND_OPS.map((k) => [k, offv(k)])) }); tq.reload(); setTmsg(t("Offset tersimpan.")); }
    catch (e: any) { setTmsg(e.message); }
  };
  const delRef = async (r: any = ref, after: () => void = () => setRefSel("auto")) => {
    if (!r || !window.confirm(t("Hapus acuan T&D {p0}?", { p0: r.name }))) return;
    setTmsg(null);
    try { await api.del(`/wells/${wellId}/tnd/${r.id}`); after(); tq.reload(); }
    catch (e: any) { setTmsg(e.message); }
  };
  const tripRefFor = (d: string) => {
    if (trSel === "") return null;
    if (trSel !== "auto") { const r = tripRefs.find((x: any) => String(x.id) === trSel); return r && r.meta?.dir === d ? r : null; }
    const cur = tr.filter((x: any) => x.dir === d && (sel === "all" || String(x.trip) === sel)).map((x: any) => new Date(x.start).getTime());
    const t0 = cur.length ? Math.min(...cur) : Infinity;
    return tripRefs.find((x: any) => x.meta?.dir === d && new Date(x.meta.start).getTime() < t0 - 60e3) || null;
  };
  // klien 25 Des: geser garis acuan trip (mis. ganti BHA HO / tricone → beda berat BHA), disimpan di offsets[arah]
  const [trOff, setTrOff] = useState<Record<string, string>>({});
  const trOffv = (r: any) => { const v = parseFloat(String(trOff[r.id] ?? "").replace(",", ".")); return Number.isFinite(v) ? v : (r.offsets?.[r.meta?.dir] ?? 0); };
  // selisih median (trip yang dilihat − acuan) di kedalaman yang sama = usulan offset
  const trSuggest = (r: any) => {
    const pts: number[][] = r.curves?.[0]?.pts || [];
    const dd = st.filter((x: any) => x.dir === r.meta?.dir && x.hk_base != null && (sel === "all" || String(x.trip) === sel))
      .map((x: any) => { const v = tndAt(pts, x.md); return v == null ? NaN : x.hk_base - v; }).filter((v: number) => Number.isFinite(v)).sort((a: number, b: number) => a - b);
    return dd.length >= 3 ? Math.round(dd[Math.floor(dd.length / 2)] * 2) / 2 : null;
  };
  const saveTrOff = async (r: any) => {
    setTmsg(null);
    try { await api.put(`/wells/${wellId}/tnd/${r.id}`, { offsets: { ...(r.offsets || {}), [r.meta.dir]: trOffv(r) } }); tq.reload(); setTmsg(t("Offset tersimpan.")); }
    catch (e: any) { setTmsg(e.message); }
  };
  const saveTrip = async () => {
    const T1 = sel === "all" ? null : tr.find((x: any) => String(x.trip) === sel);
    if (!T1) return;
    const pts = st.filter((x: any) => x.trip === T1.trip && x.dir === T1.dir && x.hk_base != null).sort((a: any, b: any) => a.md - b.md).map((x: any) => [x.md, x.hk_base]);
    setTmsg(null);
    try {
      // nama & nomor trip (TOH#1 17.5" …) dibuat server; trip yang sudah tersimpan otomatis diganti
      await api.post(`/wells/${wellId}/tnd/trip`, { dir: T1.dir, start: T1.start, end: T1.end, md_from: T1.md_from, md_to: T1.md_to, points: pts });
      tq.reload(); setTmsg(t("Trip tersimpan sebagai acuan ({p0} stand).", { p0: pts.length }));
    } catch (e: any) { setTmsg(e.message); }
  };
  const opt = (d: "TOH" | "TIH") => {
    const c = (P as any)[d] as string, ex = d === "TOH" ? P.target : (P.dark ? "#B48CFF" : "#7B4FD6");
    const s = st.filter((x: any) => x.dir === d);
    const BEND_KLB = lim[d];
    // klien 20 Des: skala hookload minimal 20 klb (skala otomatis 37–43 klb membuat noise 2 klb tampak seperti set-down)
    // acuan T&D: model trip out (TOH) / trip in (TIH) + rotate off bottom, PU / SO / ROT saat drilling, catatan trip di Excel
    const nmMdlOp: Record<string, string> = { TOH: t("T&D model trip out"), TIH: t("T&D model trip in") }, nmRob = t("T&D rotate off bottom");
    // klien 28 Des: PU, SO dan ROT saat drilling dari Excel tampil ketiganya di TOH maupun TIH (dulu TOH: PU + ROT, TIH: SO + ROT)
    const nmDrlOp: Record<string, string> = { PU: t("PU saat drilling"), SO: t("SO saat drilling"), ROT: t("ROT saat drilling") }, nmTrip = t("catatan trip (Excel)");
    const DRL_SYM: Record<string, string> = { PU: "triangle", SO: "path://M0,0 L10,0 L5,10 Z", ROT: "diamond" };
    const DRL_COL: Record<string, string> = { PU: P.dark ? "#5AA2FF" : "#1F5FD1", SO: P.dark ? "#FF6B6B" : "#D63A40", ROT: P.text };
    const cv: any[] = ref ? ref.curves || [] : [];
    // klien 28 Des: kesembilan model seperti grafik Excel (trip in titik-titik, trip out putus-putus, ROB titik-titik); arah lain pudar
    const mdl = cv.filter((c: any) => c.kind === "model" && ["TOH", "TIH", "ROB"].includes(c.op));
    const drl = cv.filter((c: any) => c.kind === "drill" && ["PU", "SO", "ROT"].includes(c.op));
    const trp = cv.filter((c: any) => c.kind === "trip" && c.op === d);
    const tndVals = [...mdl.flatMap((c: any) => [tndAt(c.pts, lo), tndAt(c.pts, hi), ...c.pts.filter((p: number[]) => p[0] >= lo && p[0] <= hi).map((p: number[]) => p[1])]
      .filter((v: any) => v != null).map((v: number) => v + offv(c.op))),
      ...[...drl, ...trp].flatMap((c: any) => c.pts.filter((p: number[]) => p[0] >= lo && p[0] <= hi).map((p: number[]) => p[1]))];
    const tref = tripRefFor(d), nmRef = t("acuan {p0}", { p0: tref ? String(tref.name).split(" · ")[0] + " · " + wib(tref.meta.start, true) : "" });
    const rOff = tref ? trOffv(tref) : 0;
    const refPts: number[][] = tref ? (tref.curves?.[0]?.pts || []).map((p: number[]) => [p[0], p[1] + rOff]) : [];
    const refVals = [tndAt(refPts, lo), tndAt(refPts, hi), ...refPts.filter((p) => p[0] >= lo && p[0] <= hi).map((p) => p[1])];
    // klien 28 Des: rotating weight aktual dari sensor (rotasi off-bottom, pipa diam); trip terpilih: ±3 jam dari trip
    const Tsel = sel === "all" ? null : tr.find((x: any) => String(x.trip) === sel);
    const tA = Tsel ? new Date(Tsel.start).getTime() - 3 * 3600e3 : -Infinity, tB = Tsel ? new Date(Tsel.end).getTime() + 3 * 3600e3 : Infinity;
    const rotA = rot.filter((x: any) => x.md >= lo && x.md <= hi && new Date(x.t).getTime() >= tA && new Date(x.t).getTime() <= tB);
    const nmRotA = t("ROT aktual (sensor)");
    const vals = [...s.flatMap((x: any) => [x.hk_base, x.hk_xs != null && x.hk_xs >= BEND_KLB ? x.hk_ext : null, ...(dots ? [x.hk_mv] : [])]), ...tndVals, ...refVals, ...rotA.map((x: any) => x.hk)].filter((v: any) => v != null) as number[];
    // block masuk skala hanya bila skala tidak perlu melebar > 1,5× (string dangkal: block dekat slack-off)
    const vmin = vals.length ? Math.min(...vals) : 0, vmax = vals.length ? Math.max(...vals) : 20;
    const span = Math.max(20, (vmax - vmin) * 1.15), mid = (vmin + vmax) / 2;
    let xlo = Math.max(0, Math.floor((mid - span / 2) / 5) * 5), xhi = Math.ceil((xlo + span) / 5) * 5;
    if (block != null && block < xlo && (xhi - block) <= span * 1.5) xlo = Math.max(0, Math.floor((block - 2) / 5) * 5);
    // jam WIB per stand di sisi kanan, dijarangkan supaya tidak bertumpuk (jarak minimal ±1/28 rentang kedalaman)
    const gap = (hi - lo) / 28;
    let last = -1e9;
    const lab = [...s].sort((a: any, b: any) => a.md - b.md).filter((x: any) => (x.md - last >= gap ? ((last = x.md), true) : false));
    const ids = [...new Set(s.map((x: any) => x.trip))];
    const nmBase = d === "TOH" ? t("pick-up") : t("slack-off"), nmExt = d === "TOH" ? t("overpull ≥ {p0} klb", { p0: BEND_KLB }) : t("drag ≥ {p0} klb", { p0: BEND_KLB });
    // klien 24 Des: garis = median bergulir pick-up / slack-off saja (dulu belok ke max / min di stand overpull / drag →
    // zig-zag 86,7 → 101,2 → 84,2 di BEKA 0259 943 ft); overpull / drag tampil sebagai titik merah dengan angka
    const lineVal = (x: any) => x.hk_base;
    // klien 25 Des: beberapa trip sekaligus → trip terbaru tebal, trip lebih lama pudar
    const startOf = (id: any) => new Date(tr.find((x: any) => x.trip === id)?.start || 0).getTime();
    const newest = ids.length ? ids.reduce((a: any, b: any) => (startOf(b) > startOf(a) ? b : a)) : null;
    // klien 2 Jan (Excel "12.25inHS_Motor8_TnD": TOH#1 biru, TOH#2 pink): tiap trip warna sendiri + nama di legend
    // (dulu trip lama pudar berwarna sama); garis melengkung = "smoothed line" Excel, hanya lengkung antar titik, tanpa dirata-rata
    const sm = lineMode === "smooth";
    const TRIP_COL = P.dark ? ["#5AA2FF", "#FF6FB5", "#D08A4A", "#4FD1A5", "#B48CFF"] : ["#1F5FD1", "#E0338F", "#8B4513", "#1E8A5A", "#7B4FD6"];
    const order = [...ids].sort((a: any, b: any) => startOf(a) - startOf(b));
    const colOf = (id: any) => (ids.length > 1 ? TRIP_COL[order.indexOf(id) % TRIP_COL.length] : c);
    const nameOf = (id: any) => (ids.length > 1 ? `${nmBase} ${d} · ${wib(tr.find((x: any) => x.trip === id)?.start, true)}` : nmBase);
    const series: any[] = ids.map((id, i) => {
      const rows = s.filter((x: any) => x.trip === id).sort((a: any, b: any) => a.md - b.md);
      return { name: nameOf(id), type: "line", showSymbol: false, connectNulls: false, z: id === newest ? 3 : 2, smooth: sm ? 0.35 : false,
        lineStyle: { color: colOf(id), width: id === newest ? 2.5 : 2 }, itemStyle: { color: colOf(id) },
        data: rows.map((x: any) => [lineVal(x), x.md, x]), ...(i === 0 ? { markLine: shoeMark } : {}) };
    });
    if (refPts.length) series.push({ name: nmRef, type: "line", showSymbol: false, z: 1, silent: false, smooth: sm ? 0.35 : false,
      lineStyle: { color: P.muted, width: 4, opacity: 0.55 }, itemStyle: { color: P.muted },
      data: refPts.map((p) => [p[1], p[0], { tnd: true, label: tref.name, off: rOff }]) });
    const bent = s.filter((x: any) => x.hk_xs != null && x.hk_xs >= BEND_KLB && x.hk_ext != null);
    if (bent.length) series.push({ name: nmExt, type: "scatter", symbolSize: 7, itemStyle: { color: ex }, z: 5, data: bent.map((x: any) => [x.hk_ext, x.md, x]),
      label: { show: true, position: d === "TOH" ? "right" : "left", color: ex, fontSize: 10, fontWeight: 600, formatter: (p: any) => `${d === "TOH" ? "+" : "−"}${n(p.value[2].hk_xs, 1)}` } });
    // garis acuan berat block (hookload di slips), hanya bila masuk skala
    if (block != null && block >= xlo && block <= xhi) series.push({ type: "line", data: [], silent: true,
      markLine: { symbol: "none", silent: true, data: [{ xAxis: block, lineStyle: { color: P.muted, type: "dotted", width: 1.5 }, label: { formatter: t("block {p0}", { p0: n(block, 1) }), position: "insideEndTop", color: P.muted, fontSize: 10 } }] } });
    if (dots) series.push({ name: t("median per stand"), type: "scatter", symbolSize: 4, itemStyle: { color: c, opacity: 0.5 }, data: s.map((x: any) => [x.hk_mv, x.md, x]) });
    const ffTxt = (x: any) => (x.ff == null ? "" : x.ff_csg != null && x.ff_csg !== x.ff ? `FF ${x.ff_csg}/${x.ff}` : `FF ${x.ff}`);
    mdl.forEach((m: any) => {
      const o = offv(m.op), rob = m.op === "ROB", own = m.op === d, grp = mdl.filter((x: any) => x.op === m.op), k = grp.indexOf(m);
      const col = rob ? P.text : (P as any)[m.op] || c;
      // potong di batas bawah grafik (titik interpolasi di `hi`) supaya label FF di ujung garis selalu tampak
      const vh = tndAt(m.pts, hi);
      const pts = [...m.pts.filter((p: number[]) => p[0] < hi), ...(vh != null ? [[hi, vh]] : [])];
      const info = { tnd: true, label: m.label, off: o };
      const op = rob ? 0.8 : (own ? 1 : 0.45) * (0.35 + 0.65 * (grp.length > 1 ? k / (grp.length - 1) : 1));
      series.push({ name: rob ? nmRob : nmMdlOp[m.op], type: "line", silent: false, showSymbol: false, z: own || rob ? 2 : 1,
        lineStyle: { color: col, width: own ? 1.4 : 1.1, type: m.op === "TOH" ? "dashed" : "dotted", opacity: op }, itemStyle: { color: col },
        endLabel: { show: !rob && !!ffTxt(m), formatter: ffTxt(m), color: col, fontSize: 9, distance: 2, rotate: 90, align: "right", opacity: own ? 1 : 0.6 },
        data: pts.map((p: number[]) => [p[1] + o, p[0], info]) });
    });
    // klien 28 Des: data drilling Excel berupa garis seperti Excel (SO merah, ROT hitam, PU biru)
    drl.forEach((m: any) => series.push({ name: nmDrlOp[m.op], type: "line", symbol: DRL_SYM[m.op], symbolSize: 5, showSymbol: true, z: 4,
      lineStyle: { color: DRL_COL[m.op], width: 2 }, itemStyle: { color: DRL_COL[m.op] },
      data: [...m.pts].sort((a: number[], b: number[]) => a[0] - b[0]).map((p: number[]) => [p[1], p[0], { tnd: true, label: m.label, off: 0 }]) }));
    if (rotA.length) series.push({ name: nmRotA, type: "scatter", symbol: "diamond", symbolSize: 11, z: 6, itemStyle: { color: P.dark ? "#4FC3F7" : "#0B7285", borderColor: "#fff", borderWidth: 1 },
      data: rotA.map((x: any) => [x.hk, x.md, { tnd: true, label: t("ROT aktual {p0} · {p1} rpm · {p2} mnt{p3}", { p0: wib(x.t, true), p1: x.rpm, p2: n(x.min, 1), p3: x.pumping ? " · " + t("sambil memompa") : "" }), off: 0 }]) });
    trp.forEach((m: any) => series.push({ name: nmTrip, type: "scatter", symbol: "emptyCircle", symbolSize: 7, z: 4, itemStyle: { color: P.text },
      data: m.pts.map((p: number[]) => [p[1], p[0], { tnd: true, label: m.label, off: 0 }]) }));
    if (!ids.length) series.push({ type: "line", data: [], markLine: shoeMark });
    series.push({ name: "jam", type: "scatter", symbolSize: 0, silent: true, tooltip: { show: false }, data: lab.map((x: any) => [xhi, x.md]),
      label: { show: true, position: "right", distance: 4, color: P.muted, fontSize: 10, formatter: (p: any) => hm(lab[p.dataIndex].t) } });
    return {
      animation: false, grid: { left: 58, right: 50, top: 56, bottom: 16 },
      legend: { top: 0, left: 0, icon: "roundRect", itemHeight: 4, itemWidth: 12, textStyle: { color: P.text, fontSize: 10 }, data: [...[...ids].sort((a: any, b: any) => startOf(a) - startOf(b)).map(nameOf), ...(bent.length ? [nmExt] : []), ...(dots ? [t("median per stand")] : []),
        ...(["TOH", "TIH"] as const).filter((o) => mdl.some((x: any) => x.op === o)).map((o) => nmMdlOp[o]), ...(mdl.some((x: any) => x.op === "ROB") ? [nmRob] : []), ...(["PU", "SO", "ROT"] as const).filter((o) => drl.some((x: any) => x.op === o)).map((o) => nmDrlOp[o]), ...(rotA.length ? [nmRotA] : []), ...(trp.length ? [nmTrip] : []), ...(refPts.length ? [nmRef] : [])] },
      tooltip: { ...TIP, trigger: "item", formatter: (p: any) => { const x = p.value?.[2]; if (!x) return "";
        if (x.tnd) return `${x.label}<br/>${ft(p.value[1])} ft · ${n(p.value[0], 1)} klb` + (x.off ? ` (${t("offset")} ${x.off > 0 ? "+" : ""}${n(x.off, 1)})` : ""); return t("{p0} ft · trip {p1} · {p2}<br/>median sekitar {p3} klb · {p4} {p5} klb · stand ini median {p6} klb<br/>{p7} {p8} klb", {
        p0: ft(x.md), p1: x.trip, p2: wib(x.t, true), p3: n(x.hk_base, 1), p4: d === "TOH" ? "max" : "min", p5: n(x.hk_ext, 1), p6: n(x.hk_mv, 1),
        p7: d === "TOH" ? t("overpull") : t("set-down"), p8: n(x.hk_xs, 1) }) + (x.pumping ? `<br/>${t("sambil memompa")}` : ""); } },
      xAxis: { type: "value", position: "top", min: xlo, max: xhi, name: t("hookload (klb)"), nameLocation: "middle", nameGap: 22, ...AX },
      yAxis: depthY(lo, hi), series };
  };
  const has = (d: string) => st.some((x: any) => x.dir === d);
  const T = sel === "all" ? null : tr.find((x: any) => String(x.trip) === sel);
  const ts = useFetch<any>(() => (T ? api.get(`/wells/${wellId}/trips/hookload`, { t0: T.start, t1: T.end }) : null), [wellId, T?.start, T?.end]);
  const timeOpt = () => {
    const D = ts.data, d = T.dir as "TOH" | "TIH", c = (P as any)[d] as string, ex = d === "TOH" ? P.target : (P.dark ? "#B48CFF" : "#7B4FD6");
    const s = st.filter((x: any) => x.dir === d);
    const mid = (x: any) => new Date(new Date(x.t).getTime() + (x.out_min || 0) * 30000).toISOString();   // tengah waktu bergerak stand
    return {
      animation: false, grid: { left: 58, right: 64, top: 36, bottom: 40 },
      legend: { top: 0, left: 0, icon: "roundRect", itemHeight: 4, itemWidth: 12, textStyle: { color: P.text, fontSize: 10 } },
      tooltip: { ...TIP, trigger: "axis", valueFormatter: (v: any) => (v == null ? "—" : n(v, 1)) },
      xAxis: { type: "time", ...AX, axisLabel: { ...(AX as any).axisLabel, formatter: (v: number) => hm(new Date(v).toISOString()) } },
      yAxis: [{ type: "value", scale: true, name: t("hookload (klb)"), nameLocation: "middle", nameGap: 40, ...AX },
        { type: "value", inverse: true, scale: true, name: t("bit depth (ft)"), nameLocation: "middle", nameGap: 46, ...AX, splitLine: { show: false } }],
      series: [
        { name: t("hookload (2 dtk)"), type: "line", showSymbol: false, lineStyle: { color: c, width: 1 }, itemStyle: { color: c }, data: (D?.t || []).map((x: string, i: number) => [x, D.hookload[i]]) },
        { name: t("bit depth"), type: "line", yAxisIndex: 1, showSymbol: false, lineStyle: { color: P.muted, width: 1, type: "dashed" }, itemStyle: { color: P.muted }, data: (D?.t || []).map((x: string, i: number) => [x, D.bit_depth[i]]) },
        { name: d === "TOH" ? t("median pick-up") : t("median slack-off"), type: "line", symbolSize: 5, lineStyle: { color: P.text, width: 1.5 }, itemStyle: { color: P.text },
          data: [...s].sort((a: any, b: any) => a.t.localeCompare(b.t)).map((x: any) => [mid(x), x.hk_base]) },
        { name: d === "TOH" ? t("max per stand") : t("min per stand"), type: "scatter", symbolSize: 7, itemStyle: { color: ex },
          data: s.filter((x: any) => x.hk_ext != null).map((x: any) => [mid(x), x.hk_ext]),
          markLine: block != null ? { symbol: "none", silent: true, data: [{ yAxis: block, lineStyle: { color: P.muted, type: "dotted" }, label: { formatter: t("block {p0}", { p0: n(block, 1) }), position: "insideEndTop", color: P.muted, fontSize: 10 } }] } : undefined },
      ],
    };
  };
  const tops = top.filter(pick);
  const tbl = (d: "TOH" | "TIH") => {
    const r = tops.filter((x: any) => x.dir === d).sort((a: any, b: any) => b.xs - a.xs).slice(0, 5);
    return r.length ? <table className="small" style={{ marginTop: 6 }}><thead><tr><th>MD (ft)</th><th>{t("Waktu")}</th><th>{t("Median")}</th><th>{d === "TOH" ? "Max" : "Min"}</th><th>{d === "TOH" ? t("Overpull") : t("Set-down")}</th></tr></thead>
      <tbody>{r.map((x: any, i: number) => <tr key={i}><td>{ft(x.md)}</td><td>{wib(x.t, true)}</td><td>{n(x.base, 1)}</td><td>{n(x.ext, 1)}</td><td><b>{n(x.xs, 1)}</b>{x.pumping ? " ⓟ" : ""}</td></tr>)}</tbody></table> : null;
  };
  // klien 20 Des: PNG Hookload vs depth membawa tabel per stand (urut kedalaman) dengan jam WIB; kelebihan ≥ BEND_KLB merah
  const pngTbl = (d: "TOH" | "TIH"): PngTable => ({
    title: d === "TOH" ? t("Trip out (TOH): per stand, urut kedalaman") : t("Trip in (TIH): per stand, urut kedalaman"),
    head: ["MD (ft)", t("Jam (WIB)"), t("Median (klb)"), d === "TOH" ? "Max (klb)" : "Min (klb)", d === "TOH" ? t("Overpull (klb)") : t("Set-down (klb)")],
    rows: st.filter((x: any) => x.dir === d).sort((a: any, b: any) => a.md - b.md || a.t.localeCompare(b.t))
      .map((x: any) => [ft(x.md), wib(x.t, true).replace(/ WIB$/, "").replace(/\s\d{4},?/, ""), n(x.hk_base, 1), n(x.hk_ext, 1), n(x.hk_xs, 1) + (x.pumping ? " ⓟ" : "")]),
    hot: (r) => parseFloat(String(r[4]).replace(",", ".")) >= lim[d],
  });
  const cell = (d: "TOH" | "TIH", title: string) => (
    <div style={{ border: `1px solid ${P.line}`, borderRadius: 8, background: P.card, padding: 6, minWidth: 0 }}>
      <div style={{ textAlign: "center", fontWeight: 600 }}>{title}</div>
      {has(d) ? <><Chart option={opt(d)} height={520} bg={P.bg} pngTable={pngTbl(d)} />{tbl(d)}</> : <div className="muted small" style={{ padding: 20, textAlign: "center" }}>{t("Tidak ada trip {p0} di rentang / pilihan ini.", { p0: d })}</div>}
    </div>);
  return (
    <div style={{ marginTop: 14 }}>
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap", gap: 12 }}>
        <h3 style={{ margin: 0 }}>{t("Hookload vs depth")}</h3>
        <span className="muted small">{t("dari data time-based per stand, hanya saat pipa bergerak searah trip (saat di slips tidak dihitung)")}</span>
        <span className="sp" />
        <select value={lineMode} onChange={(e) => setLineMode(e.target.value as "smooth" | "stand")} aria-label={t("Garis pick-up / slack-off")}
          title={t("Melengkung = garis lengkung antar titik stand seperti smoothed line Excel (nilai tidak diubah); lurus = garis patah antar stand.")}>
          <option value="smooth">{t("Garis: melengkung")}</option><option value="stand">{t("Garis: lurus")}</option></select>
        {secMd.length > 0 && <select value={rng} onChange={(e) => setRng(e.target.value as "trip" | "section")} aria-label={t("Rentang kedalaman")}>
          <option value="trip">{t("Kedalaman: trip")}</option><option value="section">{t("Kedalaman: seluruh section (Excel T&D)")}</option></select>}
        <select value={sel} onChange={(e) => setSel(e.target.value)}>
          <option value="all">{t("Semua trip")}</option>
          {tr.map((x: any) => <option key={x.trip} value={String(x.trip)}>{x.dir} · {wib(x.start, true)} · {ft(x.md_from)} → {ft(x.md_to)} ft</option>)}
        </select>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 8, marginTop: 8 }}>
        {(has("TOH") || !has("TIH")) && cell("TOH", t("Trip out (TOH): pick-up, titik merah = overpull"))}
        {(has("TIH") || !has("TOH")) && cell("TIH", t("Trip in (TIH): slack-off, titik ungu = drag"))}
      </div>
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
        <b className="small">{t("Acuan T&D")}</b>
        <select value={refSel} onChange={(e) => setRefSel(e.target.value)} aria-label={t("Acuan T&D")}>
          <option value="auto">{t("Otomatis (mencakup kedalaman trip)")}{refSel === "auto" && ref ? `: ${ref.name}` : ""}</option>
          <option value="">{t("Tidak ditampilkan")}</option>
          {refs.map((r: any) => <option key={r.id} value={String(r.id)}>{r.name}{r.hole_size ? ` · ${r.hole_size}"` : ""} · {ft(r.meta?.md_min)}–{ft(r.meta?.md_max)} ft</option>)}
        </select>
        {canEdit && <label className="btn small" style={{ cursor: "pointer" }}>{busy ? "…" : t("Upload Excel T&D")}
          <input type="file" accept=".xlsx,.xlsm" style={{ display: "none" }} disabled={busy} onChange={(e) => { upload(e.target.files); e.target.value = ""; }} /></label>}
        {ref && <>
          <span className="muted small">{t("Offset kalibrasi (klb):")}</span>
          {TND_OPS.map((k) => <label key={k} className="small">{k === "TOH" ? t("trip out") : k === "TIH" ? t("trip in") : t("rotate off btm")}{" "}
            <input type="number" step="0.5" style={{ width: 64 }} value={off[k] ?? ""} disabled={!canEdit} onChange={(e) => setOff({ ...off, [k]: e.target.value })} /></label>)}
          {canEdit && <button className="small" onClick={saveOff}>{t("Simpan offset")}</button>}
          {canEdit && <button className="small" onClick={() => delRef()}>{t("Hapus acuan")}</button>}
          {ref.meta?.well && <span className="muted small">{t("sumur di file: {p0}", { p0: ref.meta.well })}</span>}
        </>}
        <Err e={tq.err} />
      </div>
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap", gap: 8, marginTop: 6 }}>
        <b className="small">{t("Acuan trip sebelumnya")}</b>
        <select value={trSel} onChange={(e) => setTrSel(e.target.value)} aria-label={t("Acuan trip sebelumnya")}>
          <option value="auto">{t("Otomatis (trip tersimpan terakhir, arah sama)")}</option>
          <option value="">{t("Tidak ditampilkan")}</option>
          {tripRefs.map((r: any) => <option key={r.id} value={String(r.id)}>{r.name}{r.meta?.auto ? ` · ${t("otomatis")}` : ""}</option>)}
        </select>
        {canEdit && <button className="small" disabled={sel === "all"} title={sel === "all" ? t("Pilih satu trip di menu kanan atas dulu") : undefined} onClick={saveTrip}>{t("Simpan trip ini sebagai acuan")}</button>}
        {canEdit && trSel !== "auto" && trSel !== "" && <button className="small" onClick={() => delRef(tripRefs.find((x: any) => String(x.id) === trSel), () => setTrSel("auto"))}>{t("Hapus acuan trip")}</button>}
        {tmsg && <span className="small">{tmsg}</span>}
      </div>
      {(["TOH", "TIH"] as const).filter((d) => has(d)).map((d) => ({ d, r: tripRefFor(d) })).filter((x) => x.r).map(({ d, r }) => {
        const sg = trSuggest(r);
        return <div key={d} className="row" style={{ alignItems: "center", flexWrap: "wrap", gap: 8, marginTop: 4 }}>
          <span className="muted small">{t("Geser {p0} (klb):", { p0: String(r.name).split(" · ")[0] })}</span>
          <input type="number" step="0.5" style={{ width: 64 }} aria-label={t("Geser acuan trip {p0}", { p0: d })} value={trOff[r.id] ?? String(r.offsets?.[d] ?? 0)} disabled={!canEdit} onChange={(e) => setTrOff({ ...trOff, [r.id]: e.target.value })} />
          {canEdit && <button className="small" onClick={() => saveTrOff(r)}>{t("Simpan geser")}</button>}
          {sg != null && <span className="muted small">{t("selisih median trip ini vs acuan: {p0} klb", { p0: `${sg > 0 ? "+" : ""}${n(sg, 1)}` })}</span>}
          {sg != null && <button className="small" onClick={() => setTrOff({ ...trOff, [r.id]: String((r.offsets?.[d] ?? 0) + sg) })}>{t("Pakai selisih")}</button>}
        </div>;
      })}
      {T ? <div style={{ border: `1px solid ${P.line}`, borderRadius: 8, background: P.card, padding: 6, marginTop: 8 }}>
        <div style={{ textAlign: "center", fontWeight: 600 }}>{t("Hookload vs waktu")} · {T.dir} · {wib(T.start, true)} → {wib(T.end, true)}</div>
        <Err e={ts.err} />
        {ts.data?.t?.length ? <Chart option={timeOpt()} height={280} bg={P.bg} /> : <div className="muted small" style={{ padding: 20, textAlign: "center" }}>{ts.loading ? "…" : t("Tidak ada data hookload di jam trip ini.")}</div>}
      </div> : <div className="muted small" style={{ marginTop: 6 }}>{t("Pilih satu trip di menu kanan atas untuk melihat grafik hookload vs waktu.")}</div>}
      <div className="muted small" style={{ marginTop: 6 }}>{t("Jam di kanan grafik = jam WIB stand mulai bergerak (dijarangkan bila rapat).")}{" "}{t("Pick-up (TOH) / slack-off (TIH) per stand = median hookload saat block berjalan 6–20 ft (sesudah break-over); garis = median bergulir 5 stand di trip yang sama. Overpull = max − pick-up, drag / set-down = slack-off − min, dari seluruh gerak stand; titik berangka bila ≥ {p0} klb. Nilai per stand di tabel (juga di PNG, ≥ {p0} klb merah). ⓟ = sambil memompa.", { p0: `${t("drag")} ${lim.TIH} / overpull ${lim.TOH}` })}{" "}{t("Acuan trip sebelumnya: garis abu tebal = pick-up / slack-off trip tersimpan (road map untuk trip berikutnya). Trip yang selesai (≥ 5 stand, bukan casing) tersimpan otomatis dan diberi nomor per arah dan ukuran lubang (TOH#1, TIH#1, TIH#2 …); tombol Simpan trip ini sebagai acuan menyimpan ulang trip yang dipilih. Beberapa trip sekaligus: trip terbaru tebal, trip lebih lama pudar.")}{" "}{t("Acuan T&D: kurva model dari Excel (putus-putus, makin tebal = friction factor makin besar; titik-titik abu = rotate off bottom), PU / SO / ROT saat drilling dan catatan trip dari Excel. Offset kalibrasi menggeser kurva model ke sensor rig (bawaan dari baris Calibrate WellPlan bila ada).")}{" "}{t("ROT aktual (belah ketupat biru) = median hookload sensor saat string berputar off-bottom (≥ 10 rpm, ≥ 10 ft di atas dasar) dan pipa diam ≥ 1 menit; trip terpilih: ±3 jam dari trip.")}</div>
    </div>
  );
}

/** Log vs depth format SLB hal. 5: kolom T&D | Bending moment | Kecepatan turun | Deviation (DLS & inklinasi). Kedalaman ke bawah. */
function DepthLog({ wellId, stands, shoe, shoeLabel, word, t0, t1, dots }: { wellId: number; stands: any[]; shoe: number | null; shoeLabel: string; word: string; t0?: string; t1?: string; dots: boolean }) {
  const P = useContext(PalCtx), AX = axOf(P), TIP = tipOf(P), depthY = depthYof(P);
  const { can } = useApp();
  const [tally, setTally] = useState("");
  const [editTally, setEditTally] = useState(false);
  const bnd = useFetch<any>(() => api.get(`/wells/${wellId}/bending`, { tally, t0, t1 }), [wellId, tally, t0, t1]);
  const dev = useFetch<any>(() => api.get(`/wells/${wellId}/deviation`), [wellId]);
  const [whole, setWhole] = useState(false);
  const sv: any[] = dev.data?.survey || [];
  const mds = stands.map((s) => s.md);
  const tripLo = mds.length ? Math.min(...mds) : null, tripHi = mds.length ? Math.max(...mds) : null;
  const svHi = sv.length ? sv[sv.length - 1].md : 0;
  const useWhole = whole || tripLo == null;  // tanpa trip = seluruh sumur
  const pad = useWhole ? 0 : Math.max(100, ((tripHi as number) - (tripLo as number)) * 0.05);
  const lo = useWhole ? 0 : Math.max(0, Math.floor(((tripLo as number) - pad) / 100) * 100);
  const hi = useWhole ? Math.ceil(Math.max(svHi, tripHi ?? 0) / 100) * 100 || 1000 : Math.ceil(((tripHi as number) + pad) / 100) * 100;
  const shoeMark = shoe ? { symbol: "none", silent: true, data: [{ yAxis: shoe, lineStyle: { color: P.shoe, type: "dashed" }, label: { formatter: `${shoeLabel} ${ft(shoe)}`, position: "insideStartTop", color: P.muted, fontSize: 10 } }] } : undefined;
  const openArea = shoe ? { silent: true, itemStyle: { color: P.open }, data: [[{ yAxis: shoe }, { yAxis: hi }]] } : undefined;
  const grid = { left: 58, right: 12, top: 56, bottom: 16 };
  const tip = (unit: string) => ({ ...TIP, trigger: "axis", axisPointer: { type: "line", axis: "y" },
    formatter: (ps: any[]) => t("{p0} ft<br/>", { p0: ft(ps[0]?.value?.[1]) }) + ps.filter((p) => p.value?.[0] != null).map((p) => t("{p0}{p1}: {p2} {p3}", { p0: p.marker, p1: p.seriesName, p2: n(p.value[0], 1), p3: unit })).join("<br/>") });

  const tnd = {
    animation: false, grid, tooltip: tip("klb"),
    legend: { top: 0, left: 0, icon: "roundRect", itemHeight: 4, textStyle: { color: P.text, fontSize: 10 }, itemWidth: 10, data: ["TIH", "TOH"].filter((d) => stands.some((x) => x.dir === d && x.hk != null)).map((d) => t("{p0} terukur", { p0: d })) },
    xAxis: { type: "value", position: "top", name: t("hookload (klb)"), nameLocation: "middle", nameGap: 22, scale: true, ...AX },
    yAxis: depthY(lo, hi),
    series: [
      ...["TIH", "TOH"].filter((d) => stands.some((x) => x.dir === d && x.hk != null)).flatMap((d) => [
        { name: t("{p0} terukur", { p0: d }), type: "line", showSymbol: false, symbolSize: 6, connectNulls: false, lineStyle: { color: (P as any)[d], width: 2 }, itemStyle: { color: (P as any)[d] },
          data: med5(stands.filter((x) => x.dir === d), (x) => x.hk) },
        ...(dots ? [{ name: t("{p0} terukur", { p0: d }), type: "scatter", symbolSize: 4, itemStyle: { color: (P as any)[d], opacity: 0.6 }, data: stands.filter((x) => x.dir === d && x.hk != null).map((x) => [x.hk, x.md]) }] : []),
      ]),
      { name: "shoe", type: "line", data: [], markLine: shoeMark, markArea: openArea, silent: true, showInLegend: false },
    ],
  };
  const devOpt = {
    animation: false, grid: { ...grid, bottom: 44 }, tooltip: tip(""),
    legend: { top: 0, left: 0, icon: "roundRect", itemHeight: 4, textStyle: { color: P.text, fontSize: 10 }, itemWidth: 12, data: [t("Inklinasi (°)"), t("DLS (°/100 ft)")] },
    xAxis: [
      { type: "value", position: "top", min: 0, max: 90, interval: 30, name: t("Inc (°)"), nameLocation: "middle", nameGap: 22, ...AX },
      { type: "value", position: "bottom", min: 0, max: (v: any) => Math.max(5, Math.ceil(v.max)), name: t("DLS (°/100 ft)"), nameLocation: "middle", nameGap: 22, ...AX,
        axisLine: { show: true, lineStyle: { color: P.red } }, axisLabel: { color: P.red, fontSize: 11 }, nameTextStyle: { color: P.red, fontSize: 11 }, splitLine: { show: false } },
    ],
    yAxis: depthY(lo, hi),
    series: [
      { name: t("Inklinasi (°)"), type: "line", xAxisIndex: 0, showSymbol: false, lineStyle: { color: P.inc, width: 1.5 }, itemStyle: { color: P.inc },
        data: sv.map((x) => [x.inc, x.md]), markLine: shoeMark, markArea: openArea },
      { name: t("DLS (°/100 ft)"), type: "line", xAxisIndex: 1, step: "end", symbol: "none", lineStyle: { color: P.red, width: 1.5 }, itemStyle: { color: P.red },
        data: sv.map((x) => [x.dls, x.md]) },
    ],
  };
  const prof = bnd.data?.profile, br: any[] = prof?.rows || [];
  const bline = (key: string, name: string, color: string, w = 1.5) => ({ name, type: "line", symbol: "none", connectNulls: false, lineStyle: { color, width: w }, itemStyle: { color }, data: br.map((x) => [x[key], x.bit]) });
  const bndOpt = {
    animation: false, grid, tooltip: tip("klbf·ft"), legend: { top: 0, left: 0, icon: "roundRect", itemHeight: 4, textStyle: { color: P.text, fontSize: 10 }, itemWidth: 12, data: [t("BHA bawah maks"), t("BHA bawah rata-rata"), ...(prof?.jar_from != null ? [t("Jar")] : [])] },
    xAxis: { type: "value", position: "top", min: 0, max: (v: any) => Math.max(30, Math.ceil(v.max / 5) * 5), name: t("bending (klbf·ft)"), nameLocation: "middle", nameGap: 22, ...AX },
    yAxis: depthY(lo, hi),
    series: [bline("bha_max", t("BHA bawah maks"), P.red), bline("bha_avg", t("BHA bawah rata-rata"), P.TIH, 1.2), ...(prof?.jar_from != null ? [bline("jar", t("Jar"), P.jar, 1.2)] : []),
      { name: "shoe", type: "line", data: [], markLine: shoeMark, markArea: openArea, silent: true }],
  };
  // Kecepatan turun per stand (klien 10 Des: titik per menit bergerombol): panjang stand / waktu bergerak (out-of-slip → in-slip)
  const sps = stands.filter((x) => x.dir === "TIH" && x.out_min > 0 && x.ft > 0).map((x) => ({ md: x.md, v: x.ft / x.out_min, pumping: x.pumping, trip: x.trip }));
  const spOpt = {
    animation: false, grid, legend: { type: "scroll", right: 66, top: 0, left: 0, icon: "roundRect", itemHeight: 4, textStyle: { color: P.text, fontSize: 10 }, itemWidth: 12 }, tooltip: tip(t("ft/mnt")),
    xAxis: { type: "value", position: "top", min: 0, name: t("turun (ft/mnt)"), nameLocation: "middle", nameGap: 22, ...AX }, yAxis: depthY(lo, hi),
    series: [
      ...(dots ? [[false, t("per stand, tanpa pompa"), P.nopump], [true, t("per stand, sambil memompa"), P.pump]].map(([pump, name, color]: any) => ({ name, type: "scatter", symbolSize: 5, itemStyle: { color, opacity: 0.8 },
        data: sps.filter((x) => !!x.pumping === pump).map((x) => [x.v, x.md]) })) : []),
      { name: t("median 5 {p0}", { p0: word }), type: "line", data: med5(sps, (x) => x.v), showSymbol: false, connectNulls: false, lineStyle: { width: 2, color: P.nopump }, itemStyle: { color: P.nopump }, markLine: shoeMark, markArea: openArea },
    ],
  };
  const cell = (title: string, sub: string, body: any) => (
    <div style={{ border: `1px solid ${P.line}`, borderRadius: 8, background: P.card, padding: 6, minWidth: 0 }}>
      <div style={{ textAlign: "center", fontWeight: 600 }}>{title}</div>
      <div className="muted small" style={{ textAlign: "center", minHeight: 18 }}>{sub}</div>
      {body}
    </div>);
  return (
    <div style={{ marginTop: 14 }}>
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap", gap: 12 }}>
        <h3 style={{ margin: 0 }}>{t("Log vs depth")}</h3>
        <span className="muted small">{t("format laporan SLB hal. 5 · kedalaman ke bawah · area oranye = open hole (di bawah shoe)")}</span>
        <span className="sp" />
        {(bnd.data?.tallies || []).length > 1 && <select value={tally || bnd.data.tally || ""} onChange={(e) => setTally(e.target.value)}>{bnd.data.tallies.map((x: any) => <option key={x.name} value={x.name}>{x.name}</option>)}</select>}
        {can("well_edit") && <button onClick={() => setEditTally((x) => !x)}>{editTally ? t("Tutup tally") : t("Tally")}</button>}
        <label className="small row" style={{ gap: 4 }}><input type="checkbox" checked={useWhole} disabled={tripLo == null} onChange={(e) => setWhole(e.target.checked)} />{" "}{t("seluruh kedalaman sumur")}</label>
      </div>
      <Err e={dev.err || bnd.err} />
      {editTally && <TallyEditor wellId={wellId} onSaved={() => { setTally(""); bnd.reload(); }} />}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 8, marginTop: 8 }}>
        {cell("T&D", t("hookload saat bergerak, median 5 {p0}", { p0: word }), <>
          <Chart option={tnd} height={TRACK_H} bg={P.bg} />
          <div className="muted small">{t("Kurva model T&D (Excel) tampil di grafik Hookload vs depth: pilih / upload di baris Acuan T&D.")}</div></>)}
        {cell(t("Bending moment"), bnd.data?.tally ? t("{p0} · estimasi dari survey", { p0: bnd.data.tally }) : t("estimasi dari survey"), prof ? <>
          <Chart option={bndOpt} height={TRACK_H} bg={P.bg} />
          <div className="muted small">{prof.bha_len != null ? t("BHA bawah = bit sampai {p0} ft. ", { p0: n(prof.bha_len, 0) }) : ""}{prof.jar_from != null ? t("Jar {p0}–{p1} ft di atas bit. ", { p0: n(prof.jar_from, 0), p1: n(prof.jar_to, 0) }) : ""}{t("Sumbu kedalaman = posisi bit.")}</div></> : (
          <div className="muted small" style={{ height: TRACK_H, display: "flex", alignItems: "center", justifyContent: "center", textAlign: "center", padding: 16, background: P.empty, borderRadius: 4 }}>
            {bnd.data?.reason === "no_survey" ? t("Belum ada survey (MD, Inc, Azi) untuk menghitung bending.") : bnd.data?.reason === "no_tally" ? t("Belum ada pipe tally. Isi lewat tombol Tally.") : "…"}
          </div>))}
        {cell(t("Kecepatan turun"), t("panjang {p0} / waktu bergerak (TIH)", { p0: word }), <Chart option={spOpt} height={TRACK_H} bg={P.bg} />)}
        {cell(t("Deviation data"), sv.length ? t("{p0} stasiun survey · Inc maks {p1}° · DLS maks {p2}°/100 ft{p3}", { p0: sv.length, p1: n(dev.data?.inc_max, 1), p2: n(dev.data?.dls_max, 1), p3: dev.data?.dls_computed ? " · DLS dihitung" : "" }) : "", sv.length
          ? <Chart option={devOpt} height={TRACK_H} bg={P.bg} />
          : <div className="muted small" style={{ height: TRACK_H, display: "flex", alignItems: "center", justifyContent: "center", textAlign: "center", padding: 16 }}>{t("Belum ada survey. Upload survey (Navita Rec 07 atau CSV / Excel MD, Inc, Azi) di Data & Upload.")}</div>)}
      </div>
      <div className="muted small" style={{ marginTop: 6 }}>{t("Bending = M = E·I·κ dari bentuk lubang: tidak bergantung kecepatan, tanpa getaran, buckling, dan efek stabilizer; bukan sensor downhole. Bagian string di luar jangkauan survey tidak dihitung.")}{" "}{t("Deviation: inklinasi (sumbu atas, 0–90°) dan DLS (merah, °/100 ft, berlaku per interval antar stasiun) dari survey. Default rentang = kedalaman trip di periode terpilih.")}</div>
    </div>
  );
}

function TripLabelCell({ trip, labels, canEdit, onSet }: { trip: any; labels: Record<string, string>; canEdit: boolean; onSet: (v: string) => void }) {
  const auto = t("{p0} (otomatis)", { p0: t(labels[trip.label] || "") });
  if (!canEdit) return <>{trip.label_auto ? auto : t(labels[trip.label] || "")}</>;
  return (
    <select value={trip.label_auto ? "" : trip.label} onChange={(e) => onSet(e.target.value)} aria-label={t("Jenis trip")}>
      <option value="">{trip.label_auto ? auto : t("kembali ke otomatis")}</option>
      {Object.entries(labels).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}
    </select>
  );
}

export default function TripPerformance() {
  const { wellId, can } = useApp();
  const [labelErr, setLabelErr] = useState<string | null>(null);
  const [showLog, setShowLog] = useState(false);   // klien 19 Des: Log vs depth jarang dipakai → disembunyikan, buka bila perlu
  const [t0, setT0] = useState(""); const [t1, setT1] = useState("");
  const [unit, setUnit] = useState("auto");
  const [tmode, setTmode] = useState("rig"); const [basis, setBasis] = useState("p75");
  const [applied, setApplied] = useState({ t0: "", t1: "", unit: "auto", target: "rig", basis: "p75" });
  const [dir, setDir] = useState<"TIH" | "TOH">("TIH");
  const [loc, setLoc] = useState("all");
  const [showTargets, setShowTargets] = useState(false);
  const [dark, setDark] = useState(() => { try { return localStorage.getItem(THEME_KEY) !== "light"; } catch { return true; } });
  const theme = (d: boolean) => { setDark(d); try { localStorage.setItem(THEME_KEY, d ? "dark" : "light"); } catch { /* */ } };
  const [dots, setDots] = useState(false);       // klien 13 Des: titik per stand di sekitar garis mengganggu → default hanya garis
  const P = dark ? DARK : LIGHT, AX = axOf(P), TIP = tipOf(P), dirC = (P as any)[dir] as string;
  const { data, err, loading, reload } = useFetch<any>(() => (wellId ? api.get(`/wells/${wellId}/trips`, applied) : null), [wellId, applied]);
  useEffect(() => { setApplied({ t0: "", t1: "", unit, target: tmode, basis }); setT0(""); setT1(""); }, [wellId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (data && !data.empty && !t0) { setT0(toLocalInput(data.t0)); setT1(toLocalInput(data.t1)); } }, [data, t0]);
  useEffect(() => { if (data?.kpi && !data.kpi[dir] && Object.keys(data.kpi).length) setDir(Object.keys(data.kpi)[0] as any); }, [data, dir]);

  const setLabel = async (tr: any, label: string) => {
    setLabelErr(null);
    try { await api.put(`/wells/${wellId}/trip-label`, { dir: tr.dir, start: tr.start, end: tr.end, label: label || null }); reload(); }
    catch (e: any) { setLabelErr(e.message); }
  };
  const word = UNIT_WORD[data?.unit || "stand"];
  const pctl = (k: string) => (data?.target_mode === "rig" && data?.basis === "p50" ? t("Median") : k);
  const hole = (h: any) => (h ? `${n(h, 2).replace(/[.,]?0+$/, "")}"` : "");
  const rigLabel = (kk: any) => {
    const b = data?.bench || {}; const bb = kk?.bench;
    const who = b.rig ? t("rig {p0}", { p0: b.rig }) : t("riwayat sumur ini");
    const sc = bb ? (bb.scope === "section" ? hole(b.hole_size) : t("semua section")) : hole(b.hole_size);
    return [who, sc, bb ? `n=${bb.n}` : ""].filter(Boolean).join(" · ");
  };
  // Rig_Section_*: acuan dari ukuran lubang yang sama; tanpa _Section bila dilonggarkan ke semua section
  const isSection = (kk: any) => { const bs = kk?.bench ? [kk.bench] : Object.values(data?.kpi?.[dir] || {}).map((x: any) => x?.bench).filter(Boolean);
    return bs.length ? bs.every((b: any) => b.scope === "section") : true; };
  const openTargets = () => { setShowTargets(true); setTimeout(() => document.getElementById("trip-targets")?.scrollIntoView({ behavior: "smooth" }), 50); };
  const k = data?.kpi?.[dir]?.[loc] ?? null;
  const locs = Object.keys(data?.kpi?.[dir] || {});
  const st = useMemo(() => (data?.stands || []).filter((s: any) => s.dir === dir && (loc === "all" || s.loc === loc)), [data, dir, loc]);

  const histOpt = (vals: number[], name: string, cap?: number) => {
    const h = histogram(vals, 20, cap);
    return { animation: false, grid: { left: 36, right: 6, top: 8, bottom: 34 }, tooltip: { ...TIP, trigger: "axis" },
      xAxis: { type: "category", data: h.x, ...AX, name, nameLocation: "middle", nameGap: 22 },
      yAxis: { type: "value", ...AX, name: t("jumlah") }, series: [{ type: "bar", data: h.y, itemStyle: { color: dirC, borderRadius: [2, 2, 0, 0] }, barCategoryGap: "10%" }] };
  };
  // klien 24 Des: label shoe di atas garis menutupi legend AM / PM crew → label di dalam plot sepanjang garis, legend di tengah
  const shoeLine = data?.shoe_md ? [{ xAxis: data.shoe_md, lineStyle: { color: P.shoe, type: "dashed" }, label: { formatter: data.shoe_label || "shoe", color: P.shoe, position: "insideEndTop", fontSize: 10 } }] : [];
  /** Garis target. Filter "Semua" dengan target cased & open berbeda: dua segmen (cased sampai shoe, open setelahnya). */
  const tgtLines = (metric: "jph" | "in_min" | "move_min", target: number | null, nd: number) => {
    const by = k?.target_by_loc, shoe = data?.shoe_md;
    const c = by?.cased?.[metric], o = by?.open?.[metric];
    if (by && shoe && c != null && o != null && c !== o && st.length) {
      const mds = st.map((x: any) => x.md), x0 = Math.min(...mds), x1 = Math.max(...mds);
      const seg = (a: number, b: number, v: number, lbl: string) => [{ coord: [a, v], lineStyle: { color: P.target, width: 2, type: "solid" }, label: { color: P.target, fontWeight: 600, textBorderColor: P.panel, textBorderWidth: 3, formatter: `${lbl} ${n(v, nd)}`, position: "insideEndTop" } }, { coord: [b, v] }];
      return [...(x0 < shoe ? [seg(x0, shoe, c, t("cased"))] : []), ...(x1 > shoe ? [seg(shoe, x1, o, t("open"))] : [])];
    }
    return target != null ? [{ yAxis: target, lineStyle: { color: P.target, width: 2, type: "solid" }, label: { color: P.target, fontWeight: 600, textBorderColor: P.panel, textBorderWidth: 3, position: "insideEndTop", formatter: `Target ${n(target, nd)}` } }] : [];
  };
  // klien 21 Des: markLine tidak memperlebar sumbu → target 12,6 stand/jam di luar skala data (maks ±6) tidak tampak
  const tgtMax = (metric: "jph" | "in_min" | "move_min", target: number | null) => {
    const by = k?.target_by_loc;
    const v = [target, by?.cased?.[metric], by?.open?.[metric]].filter((x: any) => x != null) as number[];
    return v.length ? Math.max(...v) * 1.1 : 0;
  };
  const depthOpt = (key: string, target: number | null, cap: number) => ({
    animation: false, grid: { left: 44, right: 16, top: 26, bottom: 34 }, legend: { top: 0, left: "center", icon: "roundRect", itemHeight: 4, textStyle: { color: P.text, fontSize: 11 } },
    tooltip: { ...TIP, trigger: "item", formatter: (p: any) => t("{p0}<br/>{p1} ft · {p2}{p3}", { p0: p.seriesName, p1: ft(p.value[0]), p2: n(p.value[1]), p3: p.value[2] ? `<br/>${wib(p.value[2], true)}` : "" }) },
    xAxis: { type: "value", ...AX, name: t("Measured depth (ft)"), nameLocation: "middle", nameGap: 22, scale: true },
    yAxis: { type: "value", ...AX, max: (v: any) => Math.min(Math.ceil(Math.max(v.max, tgtMax(key === "in_min" ? "in_min" : "move_min", target))), cap) },
    series: [
      ...["AM", "PM"].map((c) => ({ name: t("{p0} crew", { p0: c }), type: "bar", barWidth: 2, itemStyle: { color: (P as any)[c] },
        data: st.filter((s: any) => s.crew === c && s[key] != null).map((s: any) => [s.md, Math.min(s[key], cap), s.t]) })),
      { name: target == null ? t("P25 data") : "Target", type: "line", itemStyle: { color: P.target }, symbol: "none", data: [], markLine: { symbol: "none", silent: true,
        data: [...tgtLines(key === "in_min" ? "in_min" : "move_min", target, 2), ...shoeLine] } },
    ],
  });
  const jphOpt = useMemo(() => {
    if (!st.length) return null;
    const tgt = k?.target?.jph ?? null;
    return {
      animation: false, grid: { left: 44, right: 16, top: 26, bottom: 34 }, legend: { top: 0, left: "center", icon: "roundRect", itemHeight: 4, textStyle: { color: P.text, fontSize: 11 } },
      tooltip: { ...TIP, formatter: (ps: any[]) => { const v = ps.filter((p) => p.value?.[1] != null); return v.length ? `${ft(v[0].value[0])} ft<br/>` + v.map((p) => `${p.marker}${p.seriesName}: ${n(p.value[1], 1)} ${t("{p0}/jam", { p0: word })}`).join("<br/>") : ""; } },
      xAxis: { type: "value", ...AX, name: t("Measured depth (ft)"), nameLocation: "middle", nameGap: 22, scale: true },
      yAxis: { type: "value", ...AX, min: 0, max: (v: any) => Math.min(Math.ceil(Math.max(v.max, tgtMax("jph", tgt))), 40) },
      series: [
        ...(dots ? [{ name: t("Per {p0}", { p0: word }), type: "scatter", symbolSize: 4, itemStyle: { color: dirC, opacity: 0.4 }, data: st.filter((s: any) => s.jph != null).map((s: any) => [s.md, s.jph]) }] : []),
        { name: t("Estimasi (rata-rata 5 {p0})", { p0: word }), type: "line", showSymbol: false, connectNulls: false, itemStyle: { color: dirC }, lineStyle: { color: dirC, width: 2.5 }, areaStyle: { color: fade(dirC, "55") },
          data: perTrip(st, (s: any) => [s.md, s.jph_roll]) },
        { name: tgt == null ? t("P75 data") : "Target", type: "line", itemStyle: { color: P.target }, symbol: "none", data: [], markLine: { symbol: "none", silent: true,
          data: [...tgtLines("jph", tgt, 1), ...shoeLine] } },
      ],
    };
  }, [st, k, dir, word, dark, dots]); // eslint-disable-line react-hooks/exhaustive-deps


  const has = data && !data.empty && Object.keys(data.kpi || {}).length > 0;
  return (
    <>
      <div className="top"><h1>{t("Trip Performance")}</h1><WellSelect /><span className="sp" /></div>
      <div className="card">
        <div className="row" style={{ flexWrap: "wrap", gap: 12, alignItems: "flex-end" }}>
          <label className="f">{t("Dari (WIB)")}<input type="datetime-local" value={t0} onChange={(e) => setT0(e.target.value)} /></label>
          <label className="f">{t("Sampai (WIB)")}<input type="datetime-local" value={t1} onChange={(e) => setT1(e.target.value)} /></label>
          <label className="f">{t("Rangkaian")}
            <select value={unit} onChange={(e) => setUnit(e.target.value)}>
              <option value="auto">{t("Otomatis (stand double, atau single bila dicabut / dimasukkan per joint)")}</option>
              <option value="stand">{t("Stand DP / BHA (double ±62 ft)")}</option>
              <option value="joint">{t("Single joint (casing ±40 ft / lay down DP ±31 ft)")}</option>
            </select></label>
          <label className="f">{t("Acuan target")}
            <select value={tmode} onChange={(e) => setTmode(e.target.value)}>
              <option value="rig">{t("Historis rig (seperti SLB)")}</option>
              <option value="manual">{t("Target manual")}</option>
              <option value="period">{t("Data periode ini")}</option>
            </select></label>
          {tmode === "rig" && <label className="f">{t("Persentil")}
            <select value={basis} onChange={(e) => setBasis(e.target.value)}>
              <option value="p75">{t("P75 / P25 (25% terbaik rig)")}</option>
              <option value="p50">{t("Median rig (performa normal)")}</option>
            </select></label>}
          <button className="pri" onClick={() => setApplied({ t0, t1, unit, target: tmode, basis })} disabled={loading}>{loading ? t("Menghitung…") : t("Hitung")}</button>
          <button onClick={() => setShowTargets((x) => !x)}>{showTargets ? t("Tutup target") : t("Atur target")}</button>
          <span className="muted small">{t("Maks 14 hari. Default 7 hari terakhir data.")}{" "}{data && !data.empty ? t("Data sumur: {p0} → {p1}", { p0: wib(data.data_start, true), p1: wib(data.data_end, true) }) : ""}</span>
        </div>
        <details style={{ marginTop: 10 }}>
          <summary className="muted small">{t("Cara hitung")}</summary>
          <p className="note">
            {t("Slips dibaca dari hookload & bit depth (Navita tidak punya kanal slips), hanya saat bit ≥")}{" "}{data?.params?.off_bottom_ft ?? 100}{" "}{t("ft di atas dasar.")}
            <b>{" "}{t("In-slip")}</b>{" "}{t("= hookload ≈ berat block")}{" "}{data?.block_klb != null ? t("({p0} klb)", { p0: n(data.block_klb, 1) }) : ""} + {t("½ berat string (min {p0}, maks {p1} klb)", { p0: data?.params?.slip_margin_min_klb ?? 3, p1: data?.params?.slip_margin_klb ?? 15 })}
            {data?.threshold_klb != null ? t(" = {p0}–{p1} klb", { p0: n(data.threshold_min_klb ?? data.threshold_klb, 1), p1: n(data.threshold_klb, 1) }) : ""}{t(": set slips, sambung/lepas, torque.")}{" "}<b>{t("Moving time")}</b>{" "}{t("= string tergantung, bit bergerak satu")}{" "}{word}
            ({data?.params?.stand_min_ft ?? 45}–{data?.params?.stand_max_ft ?? 105}{" "}{t("ft).")}{" "}<b>{t("Siklus")}</b>{" "}{t("= out-of-slip → out-of-slip berikutnya;")}{" "}{word}{t("/jam = 60 / siklus (menit), garis = rolling 5")}{" "}{word}. <b>{t("Gross speed")}</b>{" "}{t("= kedalaman ditempuh / waktu berlalu termasuk berhenti. In-slip >")}{" "}{Math.round((data?.params?.in_max_s ?? 900) / 60)}{" "}{t("menit (flow check, perbaikan, menunggu) = berhenti: tidak masuk median, tetap masuk gross speed. Crew AM = 06:00–18:00 WIB. Cased / open hole dari shoe")}{" "}{data?.shoe_md ? t("{p0} ft", { p0: ft(data.shoe_md) }) : t("(belum diisi)")}{t(". Target: P75")}{" "}{word}{t("/jam, P25 in-slip & moving (makin kecil makin baik); bila belum diisi, dibandingkan dengan P75/P25 data periode ini sendiri.")}
            {data?.step_s ? t(" Resolusi data ±{p0} detik.", { p0: n(data.step_s, 0) }) : ""}
          </p>
        </details>
        {data?.target_mode === "rig" && data?.bench && <div className="note" style={{ marginTop: 10 }}>
          {data.bench.rig
            ? t("Acuan: semua trip rig {p0} di sistem ({p1}), {p2} {p3} total. Per arah, cased/open, dan ukuran lubang; bila < 30 dipakai semua section.", { p0: data.bench.rig, p1: (data.bench.wells || []).join(", "), p2: data.bench.n_total, p3: word })
            : t("Rig sumur ini belum diisi: acuan dari riwayat sumur ini saja ({p0} {p1}). Isi rig di Data & Upload supaya acuan memakai semua sumur rig yang sama.", { p0: data.bench.n_total, p1: word })}</div>}
        {data?.auto_from && <div className="note" style={{ marginTop: 10 }}>
          {t("Tidak ada stand double di rentang ini, tetapi tarikan ±20–44 ft terdeteksi: dihitung otomatis sebagai single joint.")}{" "}
          <button onClick={() => { setUnit("stand"); setApplied({ t0, t1, unit: "stand", target: tmode, basis }); }}>{t("Hitung sebagai stand")}</button></div>}
        {(data?.warnings || []).map((w: string, i: number) => <div key={i} className="err">{srvText(w)}</div>)}
        {data?.single_trips > 0 && <button style={{ marginTop: 8 }} onClick={() => { setUnit("joint"); setApplied({ t0, t1, unit: "joint", target: tmode, basis }); }}>{t("Lihat trip single")}</button>}
      </div>
      {showTargets && <div className="card" id="trip-targets"><h3>{t("Target trip performance")}</h3><TargetEditor onSaved={reload} /></div>}
      <Err e={err} />
      {data && !data.empty && <PalCtx.Provider value={P}><div className={`fcl trip${dark ? " dark" : ""}`} style={{ background: P.page, color: P.text }}>
      {has && (<>
        <div style={{ marginBottom: 12 }}>
          <div className="row" style={{ gap: 16, flexWrap: "wrap", alignItems: "center" }}>
            <div className="row" style={{ gap: 4 }}>{(["TIH", "TOH"] as const).map((d) => (
              <button key={d} className={dir === d ? "pri" : ""} disabled={!data.kpi[d]} onClick={() => setDir(d)}>{DIR_LABEL[d]}</button>))}</div>
            <div className="row" style={{ gap: 4 }}>{["all", "cased", "open"].map((l) => (
              <button key={l} className={loc === l ? "pri" : ""} disabled={!locs.includes(l)} onClick={() => setLoc(l)}>{LOC_LABEL[l]}</button>))}</div>
            <span className="muted small">{t("Lingkup:")}{" "}{data.well} · {DIR_LABEL[dir]} · {LOC_LABEL[loc]} · {k?.n ?? 0} {word}</span>
            <span className="sp" />
            <label className="small row" style={{ gap: 4 }}><input type="checkbox" checked={dots} onChange={(e) => setDots(e.target.checked)} />{" "}{t("titik per {p0}", { p0: word })}</label>
            <span className="segs"><button className={`seg${dark ? " on" : ""}`} onClick={() => theme(true)}>{t("Gelap")}</button><button className={`seg${dark ? "" : " on"}`} onClick={() => theme(false)}>{t("Terang")}</button></span>
          </div>
        </div>
        {!k ? <div className="muted">{t("Tidak ada")}{" "}{word} {DIR_LABEL[dir]}{" "}{t("di")}{" "}{LOC_LABEL[loc].toLowerCase()}{" "}{t("pada rentang ini.")}</div> : (<>
          <div className="kpis">
            <Kpi l={t("Gross trip speed")} v={`${ft(k.gross_ft_h)} ${t("ft/jam")}`} color={vsColor(k.vs.gross_ft_h, true, dark).fg}
              s={k.target.gross_ft_h != null ? t("target {p0} ft/jam · {p1}{p2}%", { p0: ft(k.target.gross_ft_h), p1: k.vs.gross_ft_h > 0 ? "+" : "", p2: n(k.vs.gross_ft_h, 0) }) : t("belum ada target")} />
            <Kpi l={t("Estimasi median {p0}/jam", { p0: word })} v={n(k.jph_med, 1)} s={t("{p0} {p1} · {p2} ft dalam {p3} jam", { p0: k.n, p1: word, p2: ft(k.ft), p3: n(k.hours, 1) })} color={dirC} />
            <Kpi l={t("Median in-slip")} v={`${n(k.in_med)} ${t("mnt")}`} s={t("P25 {p0} · P75 {p1} mnt", { p0: n(k.in_p25_data), p1: n(k.in_p75) })} />
            <Kpi l={t("Median moving time")} v={`${n(k.move_med)} ${t("mnt")}`} s={t("P25 {p0} · P75 {p1} mnt", { p0: n(k.move_p25_data), p1: n(k.move_p75) })} />
          </div>
          {k.notes.length > 0 && <div style={{ background: P.card, border: `1px solid ${P.line}`, borderLeft: `4px solid ${dark ? "#FFD166" : "#9A6700"}`, borderRadius: 8, padding: "10px 14px", marginBottom: 10 }}>
            <h3 style={{ marginTop: 0 }}>{t("Interpretasi")}</h3>{k.notes.map((x: string, i: number) => <div key={i}>⚠ {srvText(x)}</div>)}</div>}
          <KpiRow title={t("Estimasi {p0} per jam", { p0: word })} unit={t("{p0}/jam", { p0: word })}
            hist={<Chart option={histOpt(st.map((s: any) => s.jph).filter((x: any) => x != null), t("{p0}/jam", { p0: word }), 40)} height={230} bg={P.bg} />}
            chart={jphOpt && <Chart option={jphOpt} height={230} bg={P.bg} />}
            box={<TargetBox isRig={!!data?.bench?.rig} isSection={isSection(k)} onSet={openTargets} title={t("{p0}/jam", { p0: word })} unit={t("{p0}/jam", { p0: word })} med={k.jph_med} target={k.target.jph} source={k.target.source?.jph ?? (k.target.manual.jph ? "manual" : "period")} mode={data.target_mode} rigLabel={rigLabel(k)} pct={k.vs.jph} higherBetter kind={pctl("P75")} />} />
          <KpiRow title={t("In-slip time")} unit={t("menit per {p0}", { p0: word })}
            hist={<Chart option={histOpt(st.map((s: any) => s.in_min).filter((x: any) => x != null), t("menit"), 15)} height={230} bg={P.bg} />}
            chart={<Chart option={depthOpt("in_min", k.target.in_min, 15)} height={230} bg={P.bg} />}
            box={<TargetBox isRig={!!data?.bench?.rig} isSection={isSection(k)} onSet={openTargets} title="in-slip" unit="mnt" med={k.in_med} target={k.target.in_min} source={k.target.source?.in_min ?? (k.target.manual.in_min ? "manual" : "period")} mode={data.target_mode} rigLabel={rigLabel(k)} pct={k.vs.in_min} higherBetter={false} kind={pctl("P25")} />} />
          <KpiRow title={t("Moving time")} unit={t("menit per {p0}", { p0: word })}
            hist={<Chart option={histOpt(st.map((s: any) => s.out_min).filter((x: any) => x != null), t("menit"), 15)} height={230} bg={P.bg} />}
            chart={<Chart option={depthOpt("out_min", k.target.move_min, 15)} height={230} bg={P.bg} />}
            box={<TargetBox isRig={!!data?.bench?.rig} isSection={isSection(k)} onSet={openTargets} title="moving" unit="mnt" med={k.move_med} target={k.target.move_min} source={k.target.source?.move_min ?? (k.target.manual.move_min ? "manual" : "period")} mode={data.target_mode} rigLabel={rigLabel(k)} pct={k.vs.move_min} higherBetter={false} kind={pctl("P25")} />} />
          <div className="muted small" style={{ margin: "0 0 12px" }}>
            {t("Kotak kanan: hijau = lebih baik dari target, kuning = lebih buruk ≤ 10%, merah = lebih buruk > 10%. Moving time naik → drag / restriction / surge; in-slip naik → crew / handling / make-up; gross turun tapi moving normal → connection; gross turun dan moving naik → kondisi lubang.")}
          </div>
        </>)}
      </>)}
      {wellId && data && !data.empty && (data.stands || []).some((x: any) => x.hk_mv != null) && <HookDepth key={`${wellId}-${data.t0}-${data.t1}`} wellId={wellId} stands={(data.stands || []).filter((x: any) => loc === "all" || x.loc === loc)} trips={data.trips || []} top={data.hook_top || []} block={data.block_klb} rot={data.rot || []} lim={{ TIH: data.targets?.drag_klb ?? 5, TOH: data.targets?.overpull_klb ?? 5 }} canEdit={can("well_edit")} shoe={data.shoe_md} shoeLabel={data.shoe_label || "shoe"} dots={dots} />}
      {wellId && data && !data.empty && <div className="row" style={{ marginTop: 14 }}><button onClick={() => setShowLog((x) => !x)}>{showLog ? t("Sembunyikan Log vs depth") : t("Tampilkan Log vs depth")}</button></div>}
      {wellId && data && !data.empty && showLog && <DepthLog key={wellId} wellId={wellId} stands={(data.stands || []).filter((x: any) => loc === "all" || x.loc === loc)} shoe={data.shoe_md} shoeLabel={data.shoe_label || "shoe"} word={word} t0={data.t0} t1={data.t1} dots={dots} />}
      </div></PalCtx.Provider>}
      {has && (<>
        <div className="card">
          <h3>{t("Daftar trip (")}{data.trips.length})</h3>
          <div style={{ overflowX: "auto" }}>
            <table><thead><tr><th>{t("Mulai (WIB)")}</th><th>{t("Arah")}</th><th>{t("Jenis trip")}</th><th>{t("Dari → ke (ft)")}</th><th>{t("Jam")}</th><th>{word[0].toUpperCase() + word.slice(1)}</th><th>{t("Estimasi {p0}/jam (median)", { p0: word })}</th><th>{t("Gross ft/jam")}</th><th>{t("ft/jam saat bergerak")}</th><th>{t("In-slip med")}</th><th>{t("Moving med")}</th><th>{t("Berhenti")}</th><th>{t("Pompa")}</th></tr></thead>
              <tbody>{data.trips.map((t: any, i: number) => (
                <tr key={i}><td className="mono">{wib(t.start, true)}</td><td style={{ color: DIR_COLOR[t.dir] }}>{t.dir}</td><td><TripLabelCell trip={t} labels={data.trip_labels || {}} canEdit={can("event_label")} onSet={(v) => setLabel(t, v)} /></td><td className="mono">{ft(t.md_from)} → {ft(t.md_to)}</td>
                  <td className="mono">{n(t.hours, 1)}</td><td className="mono">{t.stands}</td><td className="mono">{n(t.jph_med, 1)}</td><td className="mono">{ft(t.ft_per_h)}</td><td className="mono">{ft(t.ft_per_h_moving)}</td>
                  <td className="mono">{n(t.in_med)}</td><td className="mono">{n(t.out_med)}</td><td className="mono">{t.stops || "—"}</td><td className="mono">{t.pumping_pct ? `${t.pumping_pct}%` : "—"}</td></tr>))}</tbody></table>
          </div>
          <Err e={labelErr} />
          <div className="muted small">{t("Jenis trip bertanda (otomatis) adalah perkiraan: TIH per single ±40 ft = Casing / Liner; ≥ 50% stand sambil memompa = Clean-out; selain itu DP / BHA. Pilih sendiri bila berbeda.")}</div>
          <div className="muted small">{t("Berhenti = in-slip > 15 menit. Pompa = %")}{" "}{word}{" "}{t("yang dipindahkan sambil memompa (pump out / pump in).")}</div>
        </div>
      </>)}
      {data && !data.empty && !has && !(data.warnings || []).length && <div className="card muted">{t("Tidak ada trip di rentang ini.")}</div>}
    </>
  );
}
