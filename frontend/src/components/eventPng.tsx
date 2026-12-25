import { useState } from "react";
import * as echarts from "echarts";
import { api } from "../lib/api";
import { ft, LEVEL_COLOR, wib } from "../lib/fmt";
import { lang, t } from "../lib/i18n";
import { factText } from "./ui";
import { phrOption, ROMAN, TINT, TRACKS, W } from "./PhrLog";

/** Klien 25 Des: PNG per kejadian dalam format log PHR. Snip layar log PHR (1 inci = 10 mnt) terlalu besar, jadi gambar
 *  dibuat ukuran tetap 1080 × 1350 (pas untuk WhatsApp / laporan): header kejadian + bukti, header track, log ±30 mnt
 *  (dipilih ±30 mnt / ±1 jam / ±2 jam) dengan pita penanda jam kejadian. Skala kurva tetap mengikuti template PHR. */
const WIN: [string, number][] = [["±30 mnt", 30], ["±1 jam", 60], ["±2 jam", 120]];
const WW = 1080, HH = 1350, PAD = 24, TRK_H = 196, FOOT = 40, PR = 2;

const wrap = (g: CanvasRenderingContext2D, txt: string, max: number) => {
  const out: string[] = []; let cur = "";
  for (const w of txt.split(" ")) { const nx = cur ? cur + " " + w : w; if (g.measureText(nx).width > max && cur) { out.push(cur); cur = w; } else cur = nx; }
  if (cur) out.push(cur);
  return out;
};

export async function eventPng(wellId: number, well: string | undefined, d: any, half: number) {
  const a = +new Date(d.start), b = +new Date(d.end || d.start);
  const t0 = new Date(a - half * 60_000).toISOString(), t1 = new Date(Math.max(a, b) + half * 60_000).toISOString();
  const [mon, evs] = await Promise.all([api.get(`/wells/${wellId}/monitor`, { t0, t1, points: 1500 }), api.get("/events", { well_id: wellId }).catch(() => [])]);
  if (mon?.empty || !mon?.series?.t?.length) throw new Error(t("Tidak ada data di sekitar kejadian ini."));
  const s = mon.series, ms: number[] = s.t.map((x: string) => +new Date(x));
  const has = Object.fromEntries(TRACKS.flat().filter((c) => c.k).map((c) => [c.k!, (s[c.k!] || []).some((v: any) => v != null)]));
  const y0 = +new Date(t0), y1 = +new Date(t1);
  const step = (half <= 30 ? 5 : half <= 60 ? 10 : 20) * 60_000;
  const remarks = (evs || []).filter((e: any) => e.review_status !== "Ditolak");

  // ---- header (ukuran logis; digambar 2×) ----
  const cv = document.createElement("canvas"); cv.width = WW * PR; cv.height = HH * PR;
  const g = cv.getContext("2d")!; g.scale(PR, PR);
  g.fillStyle = "#FFFFFF"; g.fillRect(0, 0, WW, HH); g.textBaseline = "top";
  const lc = LEVEL_COLOR[d.level] || "#7A8694";
  g.font = "bold 16px system-ui, sans-serif";
  const lw = g.measureText(d.level).width + 20;
  g.fillStyle = lc + "22"; g.fillRect(PAD, PAD, lw, 28); g.strokeStyle = lc; g.lineWidth = 1; g.strokeRect(PAD + 0.5, PAD + 0.5, lw - 1, 27);
  g.fillStyle = lc; g.fillText(d.level, PAD + 10, PAD + 6);
  g.fillStyle = "#1B2430"; g.font = "bold 26px system-ui, sans-serif";
  g.fillText(`${t(d.label)}${d.md ? t(" @{p0} ft", { p0: ft(d.md) }) : ""}`, PAD + lw + 14, PAD + 1);
  let y = PAD + 40;
  const day = new Date(a).toLocaleDateString(lang === "en" ? "en-GB" : "id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", year: "numeric" });
  g.font = "18px system-ui, sans-serif"; g.fillStyle = "#5B6775";
  g.fillText([well, `${day} ${wib(d.start)}${d.end && d.end !== d.start ? "–" + wib(d.end) : ""} WIB`, d.state].filter(Boolean).join(" · "), PAD, y); y += 30;
  g.font = "17px ui-monospace, SFMono-Regular, Menlo, monospace"; g.fillStyle = "#1B2430";
  for (const f of (d.facts || []).slice(0, 6)) for (const ln of wrap(g, factText(f), WW - PAD * 2)) { g.fillText(ln, PAD, y); y += 22; }
  g.font = "16px system-ui, sans-serif"; g.fillStyle = "#5B6775";
  const rep = d.repeat || {};
  const rtxt = rep.n_depth ? t("{p0}× sebelumnya di kedalaman ±{p1} ft dalam 24 jam", { p0: rep.n_depth, p1: rep.depth_ft }) : rep.n_24h ? t("{p0}× dalam 24 jam", { p0: rep.n_24h }) : "";
  if (rtxt) { g.fillText("↻ " + rtxt, PAD, y); y += 22; }
  if (d.rec) for (const ln of wrap(g, `${t("Verifikasi:")} ${t(d.rec)}`, WW - PAD * 2).slice(0, 2)) { g.fillText(ln, PAD, y); y += 21; }
  y += 8;

  // ---- header track (sama dengan PhrLog) ----
  const cw = WW - PAD * 2, x0 = PAD;
  let xl = x0;
  TRACKS.forEach((tr, i) => {
    const w = cw * W[i] / 100;
    const gr = g.createLinearGradient(xl, 0, xl + w, 0); gr.addColorStop(0, TINT[i] + "26"); gr.addColorStop(1, TINT[i] + "08");
    g.fillStyle = gr; g.fillRect(xl, y, w, TRK_H);
    const hg = g.createLinearGradient(xl, 0, xl + w, 0); hg.addColorStop(0, "#14304F"); hg.addColorStop(1, "#2F6FD1");
    g.fillStyle = hg; g.fillRect(xl, y, w, 22);
    g.fillStyle = "#FFFFFF"; g.font = "bold 13px system-ui, sans-serif"; g.textAlign = "center"; g.fillText(`TRACK ${ROMAN[i]}`, xl + w / 2, y + 4); g.textAlign = "left";
    let yy = y + 27;
    if (i === 0) {
      g.font = "bold 12px system-ui, sans-serif"; g.fillStyle = "#E03C31"; g.fillText("Time and Date", xl + 5, yy); yy += 16;
      g.font = "12px system-ui, sans-serif"; g.fillStyle = "#1B2430"; g.fillText(t("skala dirapatkan"), xl + 5, yy); yy += 22;
      g.font = "bold 12px system-ui, sans-serif"; g.fillText("Bit Depth (ft)", xl + 5, yy);
    }
    for (const c of tr) {
      const off = !c.k || !has[c.k];
      g.fillStyle = off ? "#9AA5B1" : c.color; g.font = "bold 12px system-ui, sans-serif";
      let nm = `${c.name} ${off ? "" : c.unit}`; while (g.measureText(nm).width > w - 8 && nm.length > 4) nm = nm.slice(0, -2) + "…";
      g.fillText(nm, xl + 4, yy);
      g.font = "11px ui-monospace, monospace"; g.fillText(String(c.min), xl + 4, yy + 14);
      const mx = String(c.max), mw = g.measureText(mx).width; g.fillText(mx, xl + w - 4 - mw, yy + 14);
      g.strokeStyle = off ? "#D5DCE4" : c.color; g.lineWidth = c.k === "ecd" ? 2 : 1.5; g.setLineDash(c.dash ? [4, 3] : []);
      const lx0 = xl + 8 + g.measureText(String(c.min)).width, lx1 = xl + w - 8 - mw;
      g.beginPath(); g.moveTo(lx0, yy + 20); g.lineTo(lx1, yy + 20); g.stroke(); g.setLineDash([]);
      yy += 29;
    }
    if (i === 4) { g.fillStyle = "#2FA4DC"; g.font = "bold 12px system-ui, sans-serif"; g.fillText("Remark Operation", xl + 5, yy); }
    g.strokeStyle = "#9AA5B1"; g.lineWidth = 1; g.strokeRect(xl + 0.5, y + 0.5, w - 1, TRK_H - 1);
    xl += w;
  });
  y += TRK_H;

  // ---- log (ECharts di luar layar) ----
  const ch = HH - y - FOOT;
  const div = document.createElement("div"); div.style.cssText = `position:fixed;left:-99999px;top:0;width:${cw}px;height:${ch}px`;
  document.body.appendChild(div);
  try {
    const c = echarts.init(div, undefined, { renderer: "canvas", width: cw, height: ch });
    c.setOption(phrOption({ s, ms, has, hidden: {}, events: remarks, y0, y1, step, height: ch, mark: [a, Math.max(a, b)], font: 13, pad: 26 }));
    const url = c.getDataURL({ type: "png", pixelRatio: PR, backgroundColor: "#FFFFFF" });
    c.dispose();
    const img = await new Promise<HTMLImageElement>((ok, no) => { const im = new Image(); im.onload = () => ok(im); im.onerror = no; im.src = url; });
    g.drawImage(img, x0, y, cw, ch);
  } finally { div.remove(); }

  // ---- kaki ----
  g.font = "13px system-ui, sans-serif"; g.fillStyle = "#5B6775"; g.textBaseline = "middle";
  const now = new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date());
  g.fillText(t("Format Standarisasi Template Log PHR WK Rokan · jendela {p0} · ECD ⓥ = prediksi model", { p0: t(WIN.find(([, m]) => m === half)?.[0] ?? "") }), PAD, HH - FOOT / 2);
  const tw = g.measureText(`${now} WIB`).width; g.fillText(`${now} WIB`, WW - PAD - tw, HH - FOOT / 2);

  const stamp = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Jakarta", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false })
    .format(new Date(a)).replace(/[-:]/g, "").replace(" ", "-");
  const slug = (x: string) => x.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const el = document.createElement("a");
  el.download = `paningal_${[well, d.detector].filter(Boolean).map((x) => slug(String(x))).join("_")}_${stamp}.png`;
  el.href = cv.toDataURL("image/png"); el.click();
}

export function EventPngButton({ wellId, well, d }: { wellId: number | null; well?: string; d: any }) {
  const [half, setHalf] = useState(30);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (wellId == null) return null;
  const go = async () => { setBusy(true); setErr(null); try { await eventPng(wellId, well, d, half); } catch (e: any) { setErr(e.message || String(e)); } finally { setBusy(false); } };
  return (
    <span className="row" style={{ gap: 4 }} title={err || t("Gambar kejadian format log PHR (1080 × 1350) untuk WhatsApp / laporan")}>
      <select value={half} onChange={(e) => setHalf(Number(e.target.value))} style={{ padding: "1px 4px", fontSize: 12 }}>
        {WIN.map(([l, m]) => <option key={m} value={m}>{t(l)}</option>)}</select>
      <button style={{ padding: "2px 8px", fontSize: 12 }} disabled={busy} onClick={go}>{busy ? "…" : "PNG"}</button>
      {err && <span className="small" style={{ color: "#B42318" }}>!</span>}
    </span>
  );
}
