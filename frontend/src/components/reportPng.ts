/** Klien 20 Des ("gambarnya yang eye catching"): PNG laporan 16:9 (1920 × 1080) untuk WhatsApp / slide.
 *  Header berwarna (judul, sumur, jam, logo) → kotak KPI berwarna → grafik (digambar ulang offscreen dengan huruf besar) → kaki. */
import * as echarts from "echarts";
import { api } from "../lib/api";

export type Tone = "good" | "warn" | "bad" | "neutral";
export type Kpi = { label: string; value: string; sub?: string; tone?: Tone };
const TONE: Record<Tone, { fg: string; bg: string }> = {
  good: { fg: "#1E8E3E", bg: "#E8F5EC" }, warn: { fg: "#B26A00", bg: "#FFF4E0" },
  bad: { fg: "#C62828", bg: "#FDECEC" }, neutral: { fg: "#1F3B5B", bg: "#EEF3F8" },
};
export const RF = { axis: 20, name: 20, legend: 20, label: 18 };   // ukuran huruf grafik laporan

const W = 1920, H = 1080, PAD = 40, HEAD = 128, KPI_Y = HEAD + 24, KPI_H = 150, FOOT = 52;

let logoCache: string | null | undefined;
async function logo(): Promise<string | null> {
  if (logoCache !== undefined) return logoCache ?? null;
  try { logoCache = ((await api.get("/branding/logo")) as any)?.data_url || null; } catch { logoCache = null; }
  return logoCache ?? null;
}
const img = (src: string) => new Promise<HTMLImageElement>((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });

function chartUrl(option: any, w: number, h: number): string {
  const div = document.createElement("div");
  div.style.cssText = `position:fixed;left:-10000px;top:0;width:${w}px;height:${h}px`;
  document.body.appendChild(div);
  const c = echarts.init(div, undefined, { renderer: "canvas", width: w, height: h, devicePixelRatio: 1 });
  c.setOption({ ...option, animation: false });
  (c as any).getZr().refreshImmediately();
  const url = c.getDataURL({ type: "png", pixelRatio: 1, backgroundColor: "#FFFFFF" });
  c.dispose(); div.remove();
  return url;
}

function fit(g: CanvasRenderingContext2D, s: string, max: number, size: number, bold = true, min = 12) {
  let fs = size;
  do { g.font = `${bold ? "bold " : ""}${fs}px system-ui, sans-serif`; } while (g.measureText(s).width > max && --fs > min);
}
function rr(g: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}

export async function reportPng(o: { title: string; sub: string; kpis: Kpi[]; option: any; foot?: string; file: string }) {
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
  const g = cv.getContext("2d")!;
  g.fillStyle = "#F4F6F9"; g.fillRect(0, 0, W, H);
  // header
  const gr = g.createLinearGradient(0, 0, W, 0); gr.addColorStop(0, "#14304F"); gr.addColorStop(1, "#2E75B6");
  g.fillStyle = gr; g.fillRect(0, 0, W, HEAD);
  g.fillStyle = "#E8710A"; g.fillRect(0, HEAD - 6, W, 6);
  const lg = await logo();
  let right = W - PAD;
  if (lg) {
    try {
      const im = await img(lg), lh = 84, lw = Math.min(260, im.width * (lh / im.height));
      g.fillStyle = "#FFFFFF"; rr(g, right - lw - 20, (HEAD - 6 - lh - 16) / 2, lw + 20, lh + 16, 10); g.fill();
      g.drawImage(im, right - lw - 10, (HEAD - 6 - lh) / 2, lw, lh); right -= lw + 40;
    } catch { /* logo rusak: lewati */ }
  }
  g.textBaseline = "middle"; g.fillStyle = "#FFFFFF";
  fit(g, o.title, right - PAD, 44); g.fillText(o.title, PAD, 44);
  g.fillStyle = "#D6E4F2"; fit(g, o.sub, right - PAD, 26, false); g.fillText(o.sub, PAD, 92);
  // KPI
  const n = Math.max(1, o.kpis.length), gap = 20, kw = (W - PAD * 2 - gap * (n - 1)) / n;
  o.kpis.forEach((k, i) => {
    const x = PAD + i * (kw + gap), tn = TONE[k.tone || "neutral"];
    g.fillStyle = "rgba(20,48,79,0.08)"; rr(g, x + 2, KPI_Y + 4, kw, KPI_H, 14); g.fill();
    g.fillStyle = "#FFFFFF"; rr(g, x, KPI_Y, kw, KPI_H, 14); g.fill();
    g.fillStyle = tn.bg; rr(g, x, KPI_Y, kw, KPI_H, 14); g.fill();
    g.fillStyle = tn.fg; g.fillRect(x, KPI_Y + 14, 8, KPI_H - 28);
    g.fillStyle = "#5B6775"; fit(g, k.label.toUpperCase(), kw - 44, 19); g.fillText(k.label.toUpperCase(), x + 26, KPI_Y + 30);
    g.fillStyle = tn.fg; fit(g, k.value, kw - 44, 54); g.fillText(k.value, x + 26, KPI_Y + 80);
    if (k.sub) { g.fillStyle = "#3E4A57"; fit(g, k.sub, kw - 44, 19, false); g.fillText(k.sub, x + 26, KPI_Y + 125); }
  });
  // grafik
  const cy = KPI_Y + KPI_H + 24, ch = H - cy - FOOT - 12, cw = W - PAD * 2;
  g.fillStyle = "#FFFFFF"; rr(g, PAD, cy, cw, ch, 14); g.fill();
  const ci = await img(chartUrl(o.option, cw - 24, ch - 20));
  g.drawImage(ci, PAD + 12, cy + 10);
  // kaki
  const when = new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date());
  g.font = "19px system-ui, sans-serif"; const ww = g.measureText(`${when} WIB`).width;
  g.fillStyle = "#5B6775"; g.fillText(`${when} WIB`, W - PAD - ww, H - FOOT / 2);
  if (o.foot) { fit(g, o.foot, W - PAD * 3 - ww, 19, false); g.fillText(o.foot, PAD, H - FOOT / 2); }
  const stamp = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Jakarta", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date()).replace(/[-:]/g, "").replace(" ", "-");
  const a = document.createElement("a");
  a.download = `paningal_${o.file.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}_${stamp}.png`;
  a.href = cv.toDataURL("image/png"); a.click();
}

/** sumbu & legenda grafik laporan (huruf besar) */
export const RAX = {
  axisLine: { lineStyle: { color: "#9AA5B1" } }, axisTick: { lineStyle: { color: "#9AA5B1" } },
  axisLabel: { color: "#3E4A57", fontSize: RF.axis }, splitLine: { lineStyle: { color: "#E6EAF0" } },
  nameTextStyle: { color: "#3E4A57", fontSize: RF.name, fontWeight: 600 },
};
