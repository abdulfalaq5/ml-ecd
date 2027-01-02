import * as echarts from "echarts";
import { t } from "../lib/i18n";
import { phrOption, ROMAN, TINT, W, type Cv } from "./PhrLog";

/** Klien 1 Jan: log PHR WK Rokan bisa diunduh PNG (satu gambar seluruh rentang) dan PDF (A4, 1 inci = 10 menit,
 *  60 menit per halaman). Header track digambar di canvas, sama dengan PNG per kejadian. */
export const TRK_H = 196;
const MIN10 = 600_000;

/** Header 5 track (nama kurva, satuan, skala) di canvas 2D, ukuran logis. */
export function drawTrackHeader(g: CanvasRenderingContext2D, x0: number, y: number, cw: number, tracks: Cv[][], has: Record<string, boolean>, timeLabel: string) {
  let xl = x0;
  g.textBaseline = "top";
  tracks.forEach((tr, i) => {
    const w = cw * W[i] / 100;
    const gr = g.createLinearGradient(xl, 0, xl + w, 0); gr.addColorStop(0, TINT[i] + "26"); gr.addColorStop(1, TINT[i] + "08");
    g.fillStyle = gr; g.fillRect(xl, y, w, TRK_H);
    const hg = g.createLinearGradient(xl, 0, xl + w, 0); hg.addColorStop(0, "#14304F"); hg.addColorStop(1, "#2F6FD1");
    g.fillStyle = hg; g.fillRect(xl, y, w, 22);
    g.fillStyle = "#FFFFFF"; g.font = "bold 13px system-ui, sans-serif"; g.textAlign = "center"; g.fillText(`TRACK ${ROMAN[i]}`, xl + w / 2, y + 4); g.textAlign = "left";
    let yy = y + 27;
    if (i === 0) {
      g.font = "bold 12px system-ui, sans-serif"; g.fillStyle = "#E03C31"; g.fillText("Time and Date", xl + 5, yy); yy += 16;
      g.font = "12px system-ui, sans-serif"; g.fillStyle = "#1B2430"; g.fillText(timeLabel, xl + 5, yy); yy += 22;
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
}

/** Render log PHR (ECharts di luar layar) → gambar. */
export async function renderLog(opt: any, w: number, h: number, pr: number): Promise<HTMLImageElement> {
  const div = document.createElement("div"); div.style.cssText = `position:fixed;left:-99999px;top:0;width:${w}px;height:${h}px`;
  document.body.appendChild(div);
  try {
    const c = echarts.init(div, undefined, { renderer: "canvas", width: w, height: h });
    c.setOption(opt);
    const url = c.getDataURL({ type: "png", pixelRatio: pr, backgroundColor: "#FFFFFF" });
    c.dispose();
    return await new Promise<HTMLImageElement>((ok, no) => { const im = new Image(); im.onload = () => ok(im); im.onerror = no; im.src = url; });
  } finally { div.remove(); }
}

type Arg = { s: Record<string, any[]>; ms: number[]; has: Record<string, boolean>; hidden: Record<string, boolean>; events: any[]; tracks: Cv[][];
  y0: number; y1: number; well?: string; manual: boolean };

const WW = 1080, PAD = 24, CAP = 40, FOOT = 34;
const fmtNow = () => new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date());
const fmtRange = (a: number, b: number) => {
  const f = new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
  return `${f.format(new Date(a))} – ${f.format(new Date(b))} WIB`;
};
const stampOf = (v: number) => new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Jakarta", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false })
  .format(new Date(v)).replace(/[-:]/g, "").replace(" ", "-");
const slug = (x: string) => x.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const fileName = (well: string | undefined, a: number, ext: string) => `paningal_${[well, "log-phr"].filter(Boolean).map((x) => slug(String(x))).join("_")}_${stampOf(a)}.${ext}`;
const footText = (manual: boolean) => t("Format Standarisasi Template Log PHR WK Rokan · ECD ⓥ = prediksi model") + (manual ? " · " + t("skala manual") : "");

function caption(g: CanvasRenderingContext2D, well: string | undefined, a: number, b: number, extra = "") {
  g.textBaseline = "middle"; g.fillStyle = "#1B2430"; g.font = "bold 20px system-ui, sans-serif";
  g.fillText([well, t("Log PHR WK Rokan")].filter(Boolean).join(" · "), PAD, CAP / 2 + 4);
  g.font = "16px system-ui, sans-serif"; g.fillStyle = "#5B6775";
  const r = fmtRange(a, b) + extra, tw = g.measureText(r).width;
  g.fillText(r, WW - PAD - tw, CAP / 2 + 4);
}

function footer(g: CanvasRenderingContext2D, h: number, manual: boolean, right: string) {
  g.textBaseline = "middle"; g.font = "13px system-ui, sans-serif"; g.fillStyle = "#5B6775";
  g.fillText(footText(manual), PAD, h - FOOT / 2);
  const tw = g.measureText(right).width; g.fillText(right, WW - PAD - tw, h - FOOT / 2);
}

/** PNG: seluruh rentang yang tampil, skala waktu sama dengan layar (1 inci = 10 mnt = 96 px, dirapatkan bila sangat panjang). */
export async function exportPhrPng(x: Arg) {
  const cw = WW - PAD * 2, mins = (x.y1 - x.y0) / MIN10;
  const full = mins * 96, lh = Math.min(full, 9000) + 20;
  const step = MIN10 * ([1, 3, 6, 18, 36, 144].find((k) => (lh / mins) * k >= 40) ?? 432);
  const pr = lh > 4000 ? 1 : 2;
  const img = await renderLog(phrOption({ s: x.s, ms: x.ms, has: x.has, hidden: x.hidden, events: x.events, y0: x.y0, y1: x.y1, step, height: lh, tracks: x.tracks, font: 12 }), cw, lh, pr);
  const H = CAP + TRK_H + lh + FOOT;
  const cv = document.createElement("canvas"); cv.width = WW * pr; cv.height = H * pr;
  const g = cv.getContext("2d")!; g.scale(pr, pr);
  g.fillStyle = "#FFFFFF"; g.fillRect(0, 0, WW, H);
  caption(g, x.well, x.y0, x.y1);
  drawTrackHeader(g, PAD, CAP, cw, x.tracks, x.has, full > 9000 ? t("skala dirapatkan") : "1 inch : 10 min");
  g.drawImage(img, PAD, CAP + TRK_H, cw, lh);
  footer(g, H, x.manual, `${fmtNow()} WIB`);
  const a = document.createElement("a"); a.download = fileName(x.well, x.y0, "png"); a.href = cv.toDataURL("image/png"); a.click();
}

/** PDF A4 tegak: tiap halaman 60 menit pada skala cetak 1 inci = 10 menit (log 6 inci), header track di tiap halaman. */
export const PDF_MAX_PAGES = 96;
export async function exportPhrPdf(x: Arg) {
  const PAGE = 6 * MIN10;
  const a0 = Math.floor(x.y0 / PAGE) * PAGE, pages = Math.max(1, Math.ceil((x.y1 - a0) / PAGE));
  if (pages > PDF_MAX_PAGES) throw new Error(t("Rentang terlalu panjang untuk PDF ({p0} halaman, maks {p1} = 4 hari). Persempit rentang di Picker.", { p0: pages, p1: PDF_MAX_PAGES }));
  const { jsPDF } = await import("jspdf");
  // halaman A4 (8,27 × 11,69 in) dengan kanvas logis selebar WW px → 1 in = WW / 7,67 px (margin 0,3 in kiri-kanan)
  const PW = 8.27, PH = 11.69, M = 0.3, scale = WW / (PW - 2 * M);       // px per inci
  const cw = WW - PAD * 2, lh = Math.round(6 * scale) + 20;   // log tepat 6 inci (+ padding grafik 2 × 10 px)
  const H = Math.round((PH - 2 * M) * scale);
  const doc = new jsPDF({ unit: "in", format: "a4", orientation: "portrait", compress: true });
  for (let p = 0; p < pages; p++) {
    const y0 = a0 + p * PAGE, y1 = y0 + PAGE;
    const img = await renderLog(phrOption({ s: x.s, ms: x.ms, has: x.has, hidden: x.hidden, events: x.events, y0, y1, step: MIN10, height: lh, tracks: x.tracks, font: 12 }), cw, lh, 2);
    const cv = document.createElement("canvas"); cv.width = WW * 2; cv.height = H * 2;
    const g = cv.getContext("2d")!; g.scale(2, 2);
    g.fillStyle = "#FFFFFF"; g.fillRect(0, 0, WW, H);
    caption(g, x.well, y0, y1);
    drawTrackHeader(g, PAD, CAP, cw, x.tracks, x.has, "1 inch : 10 min");
    g.drawImage(img, PAD, CAP + TRK_H, cw, lh);
    footer(g, H, x.manual, t("Halaman {p0} / {p1} · dicetak {p2} WIB", { p0: p + 1, p1: pages, p2: fmtNow() }));
    if (p) doc.addPage("a4", "portrait");
    doc.addImage(cv.toDataURL("image/jpeg", 0.9), "JPEG", M, M, PW - 2 * M, PH - 2 * M);
  }
  doc.save(fileName(x.well, x.y0, "pdf"));
}
