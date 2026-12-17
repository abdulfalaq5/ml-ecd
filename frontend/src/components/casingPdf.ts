/** PDF Casing Alert (klien 18 Des): ekspor PNG dari PowerPoint pecah (96 dpi + kompresi WhatsApp). PDF dibuat langsung di
 *  browser dengan tata letak sama seperti PowerPoint: teks & tabel vektor (tajam di zoom berapa pun), grafik gambar 3×. */
import type * as echarts from "echarts";

export type PdfZone = { level: string; title: string; a: number; b: number; desc?: string; rec?: string; color: string };
export type PdfNotes = { tight_spot: string; mud: string; break_circ: string };

// font standar PDF (Helvetica) hanya punya huruf WinAnsi: simbol lain diganti padanan ASCII
const MAP: Record<string, string> = { "→": "->", "←": "<-", "≥": ">=", "≤": "<=", "−": "-", "ⓥ": "(v)", "▲": "", "△": "", "≈": "~", "±": "+/-", "…": "...", "”": "\"", "“": "\"" };
const san = (s: string) => (s || "").replace(/[^\x00-\xFF‘’“”–—•…€™]/g, (c) => MAP[c] ?? "");
const rgb = (hex: string): [number, number, number] => { const h = (hex || "333333").replace("#", ""); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) || 0) as any; };
const ft = (v: number) => Math.round(v).toLocaleString("en-US");

export async function buildCasingPdf(a: { heading: string; logo: string | null; sub: string; facts: string[]; team: string; sch: echarts.ECharts;
  trk: echarts.ECharts; zones: PdfZone[]; notes: PdfNotes; file: string }) {
  const [{ jsPDF }, { default: autoTable }] = await Promise.all([import("jspdf"), import("jspdf-autotable")]);
  const W = 13.333, H = 7.5;
  const doc = new jsPDF({ unit: "in", format: [W, H], orientation: "landscape", compress: true });
  const NAVY = "1F3B5B", TXT = "333333", MUTED = "6B7480", BORDER = "B8C0CA";
  const color = (c: string) => doc.setTextColor(...rgb(c));
  const font = (size: number, style: "normal" | "bold" | "italic" | "bolditalic" = "normal", c = TXT) => { doc.setFont("helvetica", style); doc.setFontSize(size); color(c); };
  const box = (x: number, y: number, w: number, h: number) => { doc.setDrawColor(...rgb(BORDER)); doc.setLineWidth(0.75 / 72); doc.rect(x, y, w, h); };
  const img = (data: string, x: number, y: number, w: number, h: number) => {   // contain, di tengah kotak
    const p = doc.getImageProperties(data), k = Math.min(w / p.width, h / p.height), iw = p.width * k, ih = p.height * k;
    doc.addImage(data, p.fileType || "PNG", x + (w - iw) / 2, y + (h - ih) / 2, iw, ih, undefined, "FAST");
  };
  const chart = (c: echarts.ECharts) => c.getDataURL({ type: "png", pixelRatio: 3, backgroundColor: "#FFFFFF" });
  const footer = () => { font(7, "normal", MUTED); doc.text(san(`Paningal · ${new Date().toLocaleString("id-ID", { timeZone: "Asia/Jakarta" })} WIB`), W - 0.38, H - 0.1, { align: "right" }); };

  // ---- halaman 1: peta
  font(18, "bold", NAVY); doc.text(san(a.heading), 0.4, 0.45, { maxWidth: 10.9 });
  if (a.sub) { font(10, "bold"); doc.text(san(a.sub), 0.4, 0.67, { maxWidth: 10.9 }); }
  if (a.logo) { try { img(a.logo, 11.35, 0.1, 1.6, 0.55); } catch { /* logo rusak: lewati */ } }
  if (a.team) { font(9, "bold"); doc.text(san(a.team), a.logo ? 11.2 : 12.95, 0.45, { align: "right" }); }
  box(0.4, 0.8, 3.9, 4.35); font(12, "bold"); doc.text("Well Schematic", 0.5, 1.05);
  img(chart(a.sch), 0.45, 1.15, 3.8, 3.95);
  img(chart(a.trk), 4.5, 0.75, 8.45, 4.1);

  box(4.5, 4.95, 8.45, 2.3);
  font(12, "bold", NAVY); doc.text(`${a.zones.length} alert`, 4.58, 5.17);
  let y = 5.36;
  a.zones.slice(0, 9).forEach((z, i) => {
    font(8.5, z.level === "WARNING" ? "bold" : "normal", z.color);
    doc.text(san(`${i + 1}. ${z.level === "WARNING" ? "[W]" : "[A]"} ${z.title} — ${ft(z.a)}–${ft(z.b)}'`), 4.58, y, { maxWidth: 8.3 }); y += 0.19;
  });
  if (a.zones.length > 9) { font(8.5, "normal", MUTED); doc.text(`... +${a.zones.length - 9} (see table)`, 4.58, y); }

  const nb = (v: string) => (v && v.trim() ? v.trim() : "Type here...");
  const para = (x: number, y0: number, w: number, h: number, title: string, parts: [string, string, boolean][]) => {
    box(x, y0, w, h); font(11, "bold", NAVY); doc.text(title, x + 0.08, y0 + 0.2);
    let yy = y0 + 0.38;
    for (const [label, body, it] of parts) {
      font(8.5, "bold"); const lw = label ? doc.getTextWidth(label) : 0;
      if (label) doc.text(label, x + 0.08, yy);
      font(8.5, it ? "italic" : "normal");
      const lines = doc.splitTextToSize(san(body), w - 0.16 - lw) as string[];
      lines.forEach((l, k) => { if (yy < y0 + h - 0.04) doc.text(l, x + 0.08 + (k === 0 ? lw : 0), yy); yy += 0.14; });
    }
  };
  para(0.4, 5.25, 3.9, 0.95, "Wiper trip & conditioning before casing", [["Tight spot / overpull: ", nb(a.notes.tight_spot), false], ["Mud conditioning: ", nb(a.notes.mud), true]]);
  para(0.4, 6.3, 3.9, 0.95, "Recommended break circulation depth", nb(a.notes.break_circ).split("\n").filter(Boolean).map((l) => ["", `• ${l}`, true] as [string, string, boolean]));
  if (a.facts.length) {
    let fs = 7, lines: string[] = [];
    for (; fs >= 5; fs -= 0.5) { font(fs); lines = doc.splitTextToSize(san(a.facts.join("  ·  ")), 9.6); if (lines.length <= 2) break; }
    lines.slice(0, 2).forEach((l, k) => doc.text(l, 0.4, 7.33 + k * fs / 72 * 1.15));
  }
  footer();

  // ---- halaman 2+: tabel alert
  if (a.zones.length) {
    doc.addPage([W, H], "landscape");
    font(18, "bold", NAVY); doc.text(san(`${a.heading} — alerts & recommendations`), 0.4, 0.5, { maxWidth: 12.5 });
    autoTable(doc, {
      startY: 0.7, margin: { left: 0.4, right: 0.4, top: 0.6, bottom: 0.35 }, tableWidth: 12.5,
      head: [["#", "Level", "Alert", "Interval (ft MD)", "Evidence", "Recommendation"]],
      body: a.zones.map((z, i) => [String(i + 1), z.level, san(z.title), `${ft(z.a)}–${ft(z.b)}`, san(z.desc || ""), san(z.rec || "")]),
      styles: { font: "helvetica", fontSize: 8.5, textColor: rgb(TXT), lineColor: rgb(BORDER), lineWidth: 0.5 / 72, cellPadding: 0.05, valign: "top", overflow: "linebreak" },
      headStyles: { fillColor: rgb(NAVY), textColor: [255, 255, 255], fontStyle: "bold", fontSize: 9 },
      columnStyles: { 0: { cellWidth: 0.35 }, 1: { cellWidth: 0.85 }, 2: { cellWidth: 2.0 }, 3: { cellWidth: 1.25 }, 4: { cellWidth: 3.4 }, 5: { cellWidth: 4.65 } },
      didParseCell: (d: any) => {
        if (d.section !== "body") return;
        const z = a.zones[d.row.index];
        if (d.column.index === 0 || d.column.index === 2) { d.cell.styles.textColor = rgb(z.color); d.cell.styles.fontStyle = "bold"; }
        if (d.column.index === 1) { d.cell.styles.textColor = rgb(z.level === "WARNING" ? "D63A40" : "8A6500"); d.cell.styles.fontStyle = "bold"; }
      },
      didDrawPage: () => footer(),
    });
  }
  doc.save(`${a.file.replace(/[^\w.-]+/g, "_")}.pdf`);
}
