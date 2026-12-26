import { useEffect, useRef, type ReactNode } from "react";
import * as echarts from "echarts";
import { NavLink, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/ctx";
import { LEVEL_COLOR, RATHOLE, ZONE_LABEL } from "../lib/fmt";
import { Logo } from "./Logo";
import { lang, setLang, t } from "../lib/i18n";

// Urutan menu (klien 9 Des): persiapan sumur → operasi → riwayat; tanpa judul "Dashboard inti".
// Model ML, Pengaturan, dan Panduan hanya untuk Admin.
const GROUPS = [
  [["1", t("Model ML"), "/model"], ["2", t("Data & Upload"), "/data"], ["3", t("Formasi & FG"), "/formasi"], ["4", t("Profil Depth"), "/profil"]],
  [["5", t("Live Monitor"), "/monitor"], ["6", t("Ramalan ECD"), "/ramalan"], ["7", t("Trip Performance"), "/trip"]],
  [["8", t("Riwayat Event"), "/event"]],
];
const CORE = GROUPS.flat();
// Dashboard Analytics (klien 9 Des): 1 Anomali, 2 Persiapan Running Casing, 3 PWD Blackout
const ANALYTICS = [["D", t("Dashboard Analytics"), "/analytics"], ["A", t("Analisis Anomali"), "/anomali"], ["C", t("Wellbore Quality & Casing Readiness"), "/casing"], ["B", t("Simulasi PWD Blackout"), "/blackout"]];
const SUP = [["0", "Overview", "/"], ["R", t("Laporan"), "/laporan"], ["S", t("Pengaturan"), "/pengaturan"], ["?", t("Panduan"), "/panduan"]];
export const ADMIN_PAGES = ["/model", "/pengaturan", "/panduan"];
// klien 19 Des: menu yang tidak terpakai disembunyikan supaya dashboard ringkas. Halaman tetap ada (bisa dibuka lewat
// alamatnya); hapus path dari daftar ini untuk menampilkannya lagi.
export const HIDDEN_PAGES = ["/blackout"];   // Laporan tetap (klien 19 Des: uji regresi ECD); klien 25 Des: Analisis Anomali ditampilkan lagi
const visible = ([, , h]: string[]) => !HIDDEN_PAGES.includes(h);

/** Ganti password sendiri untuk akun User (halaman Pengaturan hanya untuk Admin). */
async function changeMyPassword() {
  const oldPw = prompt(t("Password lama:"));
  if (!oldPw) return;
  const newPw = prompt(t("Password baru (minimal 8 karakter):"));
  if (!newPw) return;
  if (newPw.length < 8) { alert(t("Password baru minimal 8 karakter.")); return; }
  try { await api.post("/auth/password", { old_password: oldPw, new_password: newPw }); alert(t("Password diganti.")); }
  catch (e: any) { alert(e.message || String(e)); }
}

export function Layout({ children }: { children: ReactNode }) {
  const { user, logout, can, wellId } = useApp();
  // klien (p): dari ECD Forecast, Data & Upload langsung membuka sumur yang sama (menu lain tetap lewat Rig & Sumur)
  const fromForecast = useLocation().pathname === "/ramalan";
  const sup = SUP.slice(1).filter(visible).filter(([, , h]) => !ADMIN_PAGES.includes(h) || can("users"));
  const item = ([k, l, h]: string[]) => (
    <NavLink key={k} to={h} state={h === "/data" && fromForecast ? { openWell: wellId } : undefined} end={h === "/"} className={({ isActive }) => "it" + (isActive ? " on" : "")}>
      <span className="k">{k}</span>{l}
    </NavLink>
  );
  return (
    <div className="app">
      <nav className="nav" aria-label={t("Navigasi utama")}>
        <div className="brand">
          <Logo size={18} />
        </div>
        {item(SUP[0])}
        {GROUPS.map((g, i) => <div key={i} className="navgrp">{g.filter(([, , h]) => !ADMIN_PAGES.includes(h) || can("users")).map(item)}</div>)}
        <span className="sec">{t("ANALYTICS")}</span>
        {ANALYTICS.filter(visible).map(item)}
        {sup.length > 0 && <span className="sec">{t("PENDUKUNG")}</span>}
        {sup.map(item)}
        <div className="me">
          <span>{user?.username}</span>
          <span className="muted small">{t("Peran:")}{" "}{user?.role_label}{" "}{t("· akun lokal")}</span>
          <span className="row small" title={t("Bahasa tampilan")}>
            {(["en", "id"] as const).map((l) => <button key={l} className={lang === l ? "pri" : ""} style={{ padding: "1px 8px" }} onClick={() => lang !== l && setLang(l)}>{l.toUpperCase()}</button>)}
          </span>
          {!can("users") && <a href="#" onClick={(e) => { e.preventDefault(); changeMyPassword(); }}>{t("Ganti password")}</a>}
          <a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>{t("Keluar")}</a>
        </div>
      </nav>
      <main className="main">{children}</main>
    </div>
  );
}

export function Level({ v, big }: { v?: string | null; big?: boolean }) {
  const c = LEVEL_COLOR[v || "UNAVAILABLE"] || "#7A8694";
  return <span className="lvl" style={{ background: c + "22", color: c, border: `1px solid ${c}55`, fontSize: big ? 16 : undefined, padding: big ? "4px 12px" : undefined }}>{v || "UNAVAILABLE"}</span>;
}

/** Penanda zona kedalaman sebuah indikasi (hanya muncul bila sumur punya zona rathole). */
export function ZoneTag({ z }: { z?: string | null }) {
  if (!z) return null;
  const hot = z === "rathole";
  return <span className="lvl" style={{ background: hot ? RATHOLE + "22" : "#EEF1F5", color: hot ? "#8A4B00" : "#5B6775", border: `1px solid ${hot ? RATHOLE + "66" : "#D5DCE4"}` }}>{ZONE_LABEL[z] || z}</span>;
}

/** Tipe sumur dihitung dari survey (backend core/welltype.py); urutan grup di pemilih Room. */
const WELL_TYPES: [string | null, string][] = [["Horizontal", "Horizontal"], ["J", "J-type"], ["S", "S-type"], ["Vertical", "Vertical"], [null, t("Belum ada survey")]];

export function WellSelect({ label = "Room" }: { label?: string }) {
  const { wells, wellId, setWellId } = useApp();
  return (
    <label className="row small muted">{label}
      <select value={wellId ?? ""} onChange={(e) => setWellId(Number(e.target.value))}>
        {wells.length === 0 && <option value="">{t("(belum ada sumur)")}</option>}
        {WELL_TYPES.map(([k, l]) => { const ws = wells.filter((w) => (w.well_type ?? null) === k); return ws.length ? (
          <optgroup key={String(k)} label={l}>{ws.map((w) => <option key={w.id} value={w.id}>{w.rig ? `${w.rig} / ` : ""}{w.name}{w.role !== "train" ? ` · ${w.role}` : ""}</option>)}</optgroup>) : null; })}
      </select>
    </label>
  );
}

export function Kpi({ l, v, s, color }: { l: ReactNode; v: ReactNode; s?: ReactNode; color?: string }) {
  return <div className="kpi"><div className="l">{l}</div><div className="v" style={{ color }}>{v}</div>{s && <div className="s">{s}</div>}</div>;
}

export function Err({ e }: { e?: string | null }) { return e ? <div className="err">{e}</div> : null; }

/** Nama halaman dari menu (untuk caption & nama file PNG). */
function pageLabel(path: string) {
  const hit = [...CORE, ...ANALYTICS, ...SUP].find(([, , to]) => to === path);
  return hit ? hit[1] : "grafik";
}

/** Simpan grafik sebagai PNG (latar putih, resolusi 2×) dengan caption: app · sumur · halaman · waktu unduh (WIB). */
export type PngTable = { title?: string; head: string[]; rows: (string | number | null)[][]; hot?: (row: (string | number | null)[]) => boolean };

/** Tabel di bawah grafik PNG (klien 20 Des: jam per stand ikut di PNG). Baris banyak → dibagi beberapa kolom blok. */
function tableHeight(tb: PngTable | undefined, width: number) {
  if (!tb || !tb.rows.length) return 0;
  const blocks = Math.max(1, Math.min(4, Math.floor(width / (tb.head.length * 150)), Math.ceil(tb.rows.length / 30)));
  const per = Math.ceil(tb.rows.length / blocks);
  return 24 + (tb.title ? 34 : 0) + (per + 1) * 30 + 16;
}
function drawTable(g: CanvasRenderingContext2D, tb: PngTable, x0: number, y0: number, width: number) {
  const blocks = Math.max(1, Math.min(4, Math.floor(width / (tb.head.length * 150)), Math.ceil(tb.rows.length / 30)));
  const per = Math.ceil(tb.rows.length / blocks), bw = width / blocks, cw = Math.min(230, (bw - 24) / tb.head.length), rh = 30, tw = cw * tb.head.length;
  let y = y0 + 24;
  g.textBaseline = "middle";
  if (tb.title) { g.fillStyle = "#1B2430"; g.font = "bold 20px system-ui, sans-serif"; g.fillText(tb.title, x0, y + 8); y += 34; }
  for (let b = 0; b < blocks; b++) {
    const bx = x0 + b * bw, rows = tb.rows.slice(b * per, (b + 1) * per);
    if (!rows.length) continue;
    g.fillStyle = "#1B2430"; g.font = "bold 17px system-ui, sans-serif";
    tb.head.forEach((h, i) => g.fillText(h, bx + i * cw, y + rh / 2));
    g.strokeStyle = "#C9D1DA"; g.lineWidth = 1.5; g.beginPath(); g.moveTo(bx, y + rh); g.lineTo(bx + tw, y + rh); g.stroke();
    rows.forEach((r, k) => {
      const ry = y + rh * (k + 1);
      if (k % 2) { g.fillStyle = "#F3F5F8"; g.fillRect(bx, ry, tw, rh); }
      const hot = tb.hot?.(r);
      g.fillStyle = hot ? "#C62828" : "#1B2430"; g.font = `${hot ? "bold " : ""}17px system-ui, sans-serif`;
      r.forEach((v, i) => g.fillText(v == null ? "—" : String(v), bx + i * cw, ry + rh / 2));
    });
  }
}

function downloadPng(c: echarts.ECharts, well: string | undefined, page: string, bg = "#FFFFFF", tb?: PngTable) {
  const src = c.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: bg, excludeComponents: ["toolbox", "dataZoom"] });
  const img = new Image();
  img.onload = () => {
    const pad = 16, capH = 44;
    const cv = document.createElement("canvas");
    cv.width = img.width + pad * 2; cv.height = img.height + capH + pad + tableHeight(tb, img.width);
    const g = cv.getContext("2d")!;
    g.fillStyle = "#FFFFFF"; g.fillRect(0, 0, cv.width, cv.height);
    const now = new Date();
    const when = new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(now);
    // klien 9 Des: tanpa nama aplikasi; caption = rig / sumur · halaman, diperkecil bila menabrak waktu unduh
    g.fillStyle = "#5B6775"; g.font = "18px system-ui, sans-serif"; g.textBaseline = "middle";
    const tw = g.measureText(`${when} WIB`).width;
    const head = `${well ? well + " · " : ""}${page}`;
    let fs = 22;
    do { g.font = `bold ${fs}px system-ui, sans-serif`; } while (g.measureText(head).width > cv.width - pad * 3 - tw && --fs > 10);
    g.fillStyle = "#1B2430";
    g.fillText(head, pad, capH / 2 + 4);
    g.fillStyle = "#5B6775"; g.font = "18px system-ui, sans-serif";
    g.fillText(`${when} WIB`, cv.width - pad - tw, capH / 2 + 4);
    g.drawImage(img, pad, capH);
    if (tb && tb.rows.length) drawTable(g, tb, pad, capH + img.height, img.width);
    const stamp = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Jakarta", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(now).replace(/[-:]/g, "").replace(" ", "-");   // 20261130-1405
    const slug = (x: string) => x.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    const a = document.createElement("a");
    a.download = `paningal_${[well, page].filter(Boolean).map((x) => slug(x!)).join("_")}_${stamp}.png`;
    a.href = cv.toDataURL("image/png");
    a.click();
  };
  img.src = src;
}

export function EChart({ option, height = 300, onReady, notMerge = true, png, bg, pngTable }: { option: any; height?: number | string; onReady?: (c: echarts.ECharts) => void; notMerge?: boolean; png?: boolean; bg?: string; pngTable?: PngTable }) {
  const ref = useRef<HTMLDivElement>(null);
  const inst = useRef<echarts.ECharts | null>(null);
  const { well } = useApp();
  const { pathname } = useLocation();
  useEffect(() => {
    if (!ref.current) return;
    inst.current = echarts.init(ref.current, undefined, { renderer: "canvas" });
    onReady?.(inst.current);
    const ro = new ResizeObserver(() => inst.current?.resize());
    ro.observe(ref.current);
    return () => { ro.disconnect(); inst.current?.dispose(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { inst.current?.setOption(option, { notMerge }); }, [option, notMerge]);
  const showPng = png ?? !(typeof height === "number" && height < 120);   // sparkline kecil (Overview) tanpa tombol
  return (
    <div className="echart-wrap" style={{ position: "relative", width: "100%" }}>
      {showPng && <button type="button" className="chart-dl" title={t("Unduh grafik sebagai PNG")}
        onClick={() => inst.current && downloadPng(inst.current, well ? (well.rig ? `${well.rig} / ${well.name}` : well.name) : undefined, pageLabel(pathname), bg, pngTable)}>
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 3v12" /><path d="m7 10 5 5 5-5" /><path d="M5 21h14" /></svg>
        PNG</button>}
      <div ref={ref} style={{ width: "100%", height }} />
    </div>
  );
}

/** Latar gradasi area grafik (klien 14 Des: Live Monitor, log PHR, dan Trip Performance senada ECD Forecast). */
export const grad = (a: string, b: string, horizontal = false) => ({ type: "linear", x: 0, y: 0, x2: horizontal ? 1 : 0, y2: horizontal ? 0 : 1,
  colorStops: [{ offset: 0, color: a }, { offset: 1, color: b }] });

export const AX = {
  axisLine: { lineStyle: { color: "#D5DCE4" } }, axisTick: { lineStyle: { color: "#D5DCE4" } },
  axisLabel: { color: "#5B6775", fontSize: 11 }, splitLine: { lineStyle: { color: "#EEF1F5" } },
  nameTextStyle: { color: "#5B6775", fontSize: 11 },
};
export const TIP = { trigger: "axis", backgroundColor: "#FFFFFF", borderColor: "#D5DCE4", textStyle: { color: "#1B2430", fontSize: 12 }, axisPointer: { type: "cross", lineStyle: { color: "#9AA5B1" } } };

/* ---- bukti kuantitatif per deteksi (backend anomaly/evidence.py): aktual vs harapan, selisih, konteks ---- */
const FACT_K: Record<string, string> = {
  spp: "SPP", flow_in: "Flow in", torque: "Torque", rpm: "RPM", wob: "WOB", hookload_pu: "Hookload P/U",
  off_bottom: t("Jarak dari dasar"), ecd_pred: "ECD ⓥ", ecd: t("ECD terukur"), flow_out_pct: "Flow out",
  active_pit: "Active pit", stationary_min: t("Pipa diam"), overbalance: t("Overbalance statis MW − PP"), mw: "MW",
  rop_slide: t("ROP sliding 1 jam"), wob_slide: t("WOB saat slide"), hole_rate: t("Kemajuan lubang"),
  spp_per_wob: t("SPP per klb WOB (≤ 0: berat tidak sampai bit)"), pickups: t("Angkat pipa"), duration_min: t("Durasi"),
};
const FACT_REF: Record<string, string> = {
  same_flow: t("harapan pada flow sama"), baseline: t("baseline 60 mnt"), before: t("sebelumnya"),
  model: "ECD ⓥ", limit: t("batas"), mw: "MW", before_6h: t("6 jam sebelumnya"), rotate_12h: t("rotate 12 jam sebelumnya"),
};
const UNIT_D: Record<string, number> = { ppg: 2, "kft·lb": 1, klb: 1, bbl: 1 };
const fx = (v: number, u: string) => fmtN(v, UNIT_D[u] ?? 0);
function fmtN(v: number, d: number) { return Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); }

/** Satu baris bukti sebagai teks polos (PNG per kejadian); isinya sama dengan <Evidence>. */
export function factText(f: any) {
  const sign = (f.d ?? 0) >= 0 ? "+" : "−";
  let x = `${FACT_K[f.k] ?? f.k} ${fx(f.v, f.unit)}`;
  x += f.exp != null ? ` ${t("vs")} ${fx(f.exp, f.unit)} ${f.unit} (${FACT_REF[f.ref] ?? f.ref}) ${sign}${fx(Math.abs(f.d), f.unit)}${f.dp != null ? ` (${sign}${Math.abs(f.dp)}%)` : ""}` : ` ${f.unit}`;
  if (f.pct != null) x += ` · ${t("lebih tinggi dari {p0}% data 6 jam terakhir", { p0: f.pct })}`;
  return x;
}

export function Evidence({ d }: { d: any }) {
  const facts: any[] = d.facts || [];
  const rep = d.repeat || {};
  return (
    <div className="small" style={{ marginTop: 2 }}>
      {facts.map((f, i) => {
        const up = (f.d ?? 0) >= 0, sign = up ? "+" : "−";
        const strong = f.pct != null && f.pct >= 95;
        return (
          <div key={i} className="mono" style={{ fontSize: 12 }}>
            <b>{FACT_K[f.k] ?? f.k}</b> {fx(f.v, f.unit)}
            {f.exp != null ? <> {t("vs")} {fx(f.exp, f.unit)} {f.unit} <span className="muted">({FACT_REF[f.ref] ?? f.ref})</span>{" "}
              <span style={{ color: Math.abs(f.dp ?? 0) >= 10 || strong ? "#B42318" : undefined }}>{sign}{fx(Math.abs(f.d), f.unit)}{f.dp != null ? ` (${sign}${Math.abs(f.dp)}%)` : ""}</span></> : <> {f.unit}</>}
            {f.pct != null && <span className="muted"> · {t("lebih tinggi dari {p0}% data 6 jam terakhir", { p0: f.pct })}{f.z != null ? ` (${f.z > 0 ? "+" : ""}${f.z}× MAD)` : ""}</span>}
          </div>
        );
      })}
      {d.ecd_po_max != null && (
        <div style={{ color: d.fg_bit != null && d.ecd_po_max > d.fg_bit ? "#B42318" : "#9A6700" }}>
          ⚑ {t("ECD di bawah sensor ±{p0} ppg ({p1}% dari ΔSPP {p2} psi; batas atas sumbatan total {p3})", { p0: fmtN(d.ecd_po_max, 2), p1: Math.round((d.po_alpha ?? 0.2) * 100), p2: fmtN(d.spp_excess_max, 0), p3: fmtN(d.ecd_po_hi_max, 2) })}
          {d.fg_bit != null && <>{t("; FG bit {p0}", { p0: fmtN(d.fg_bit, 2) })}{d.ecd_po_max > d.fg_bit ? t(" → MELEBIHI FG") : ""}</>}
        </div>
      )}
      {d.detector === "loss" && (d.no_pwd || d.note) && (
        <div style={{ color: "#9A6700" }}>⚠ {d.no_pwd ? t("Tanpa PWD: ECD ⓥ mengasumsikan kolom lumpur penuh; saat loss tekanan nyata bisa lebih rendah (bisa < MW). Cek margin ke PP.") : t("ECD terukur di bawah MW: level lumpur annulus turun. Cek margin ECD terukur ke PP.")}
          {d.overbalance_static != null ? " " + t("Overbalance statis MW − PP ≈ {p0} ppg (bila kolom penuh).", { p0: fmtN(d.overbalance_static, 2) }) : ""}</div>
      )}
      {rep.n_depth ? <div className="muted">↻ {t("{p0}× sebelumnya di kedalaman ±{p1} ft dalam 24 jam", { p0: rep.n_depth, p1: rep.depth_ft })}</div>
        : rep.n_24h ? <div className="muted">↻ {t("{p0}× dalam 24 jam", { p0: rep.n_24h })}</div> : null}
      {d.rec && <div className="muted">{t("Verifikasi:")} {t(d.rec)}</div>}
    </div>
  );
}
