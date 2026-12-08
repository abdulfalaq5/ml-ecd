import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { ago, ft, n, STATE_LABEL, C } from "../lib/fmt";
import { EChart, Err, Level } from "../components/ui";
import { t, reasonText } from "../lib/i18n";

export default function Overview() {
  const { setWellId } = useApp();
  const nav = useNavigate();
  const { data, err, loading } = useFetch<any[]>(() => api.get("/overview"), [], 60000);
  return (
    <>
      <div className="top"><h1>{t("Overview")}</h1><span className="muted small">{t("Semua sumur aktif · refresh 60 dtk")}</span><span className="sp" />{loading && <span className="muted small">{t("memuat…")}</span>}</div>
      <Err e={err} />
      {data && data.length === 0 && <div className="card empty">{t("Belum ada sumur. Upload data di halaman")}{" "}<a href="/data">{t("Data & Upload")}</a>{" "}{t("atau taruh file di folder inbox.")}</div>}
      {groupByRig((data || []).filter((w) => !w.inactive)).map(([rig, ws]) => (
        <section key={rig ?? "-"} style={{ marginBottom: 18 }}>
          <h3 style={{ margin: "4px 0 8px" }}>{rig ?? t("Tanpa rig")} <span className="muted small">{t("{p0} sumur", { p0: ws.length })}</span></h3>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" }}>
            {ws.map((w) => <WellCard key={w.id} w={w} onOpen={() => { setWellId(w.id); nav("/monitor"); }} />)}
          </div>
        </section>
      ))}
      {(data || []).some((w) => w.inactive) && (
        <details className="card" style={{ marginBottom: 12 }}>
          <summary style={{ cursor: "pointer" }}><b>{t("Tidak aktif")}</b>{" "}<span className="muted small">{t("{p0} sumur tanpa data baru > 3 hari (tidak dihitung, klik untuk membuka)", { p0: data!.filter((w) => w.inactive).length })}</span></summary>
          <table style={{ marginTop: 8 }}>
            <thead><tr><th>{t("Rig")}</th><th>{t("Sumur")}</th><th>{t("Peran")}</th><th>{t("Data terakhir:")}</th></tr></thead>
            <tbody>{[...data!.filter((w) => w.inactive)].sort((a, b) => (a.rig ?? "~").localeCompare(b.rig ?? "~") || a.name.localeCompare(b.name)).map((w) => (
              <tr key={w.id} style={{ cursor: "pointer" }} onClick={() => { setWellId(w.id); nav("/monitor"); }}>
                <td className="muted">{w.rig ?? "—"}</td><td><b>{w.name}</b></td><td><span className="chip">{w.role}</span></td><td className="small muted">{ago(w.fresh_min)}</td>
              </tr>))}</tbody>
          </table>
          <div className="small muted" style={{ marginTop: 6 }}>{t("Sumur yang sudah selesai bisa di-archive lewat Data & Upload → Edit sumur → Status archived, supaya tidak tampil di Overview.")}</div>
        </details>
      )}
      <p className="note" style={{ marginTop: 16 }}>{t("Normal berarti \"tidak ada anomali terdeteksi pada data yang tersedia\", bukan izin melanjutkan operasi. Sistem tidak memberi perintah perubahan flow / MW.")}</p>
    </>
  );
}

/** Kelompokkan kartu per rig (urut nama rig), sumur tanpa rig di akhir. */
function groupByRig(ws: any[]): [string | null, any[]][] {
  const m = new Map<string | null, any[]>();
  for (const w of ws) m.set(w.rig ?? null, [...(m.get(w.rig ?? null) || []), w]);
  return [...m.entries()].sort(([a], [b]) => (a === null ? 1 : b === null ? -1 : a.localeCompare(b)));
}

/** ΔECD = ECD − MW (ppg); oranye bila > 1 ppg (batas alert default). */
export function DeltaEcd({ v, size = 18 }: { v: number | null | undefined; size?: number }) {
  return <span className="mono" style={{ fontSize: size, color: v != null && v > 1 ? "#E07A10" : undefined }}>{v != null ? (v >= 0 ? "+" : "") + n(v) : "—"}</span>;
}

function WellCard({ w, onOpen }: { w: any; onOpen: () => void }) {
  return (
    <div className="card" style={{ cursor: "pointer", borderColor: w.level === "CRITICAL" ? "#F3C2C5" : undefined }} onClick={onOpen}>
      <div className="row"><b>{w.name}</b><span className="chip">{w.role}</span><span className="sp" /><Level v={w.level} /></div>
      <div className="muted small" style={{ margin: "4px 0 8px" }}>{w.section || t("section ?")} · {w.state ? STATE_LABEL[w.state] || w.state : "—"}{" "}{t("· bit")}{" "}{ft(w.bit_depth)}{" "}{t("ft")}</div>
      <div className="row" style={{ gap: 18 }}>
        <div><div className="muted small">{t("ECD")}{" "}{w.ecd_kind === "v" ? "ⓥ" : w.ecd_kind === "m" ? t("terukur") : ""}</div><div className="mono" style={{ fontSize: 22, color: C.ecd }}>{n(w.ecd)}</div></div>
        <div title={t("ΔECD = ECD − MW. Alert bila > batas (default 1 ppg).")}><div className="muted small">{t("ΔECD")}</div><DeltaEcd v={w.delta_ecd} /></div>
        <div title={t("FG minimum − ECD")}><div className="muted small">{t("Margin ke FG")}</div><div className="mono" style={{ fontSize: 18 }}>{n(w.margin_up)}</div></div>
        <div title={t("ECD − batas bawah (pore pressure / collapse)")}><div className="muted small">{t("Margin ke PP")}</div><div className="mono" style={{ fontSize: 18 }}>{n(w.margin_low)}</div></div>
      </div>
      {w.spark?.length > 1 && (
        <EChart height={54} option={{ animation: false, grid: { left: 0, right: 0, top: 4, bottom: 4 }, xAxis: { type: "category", show: false }, yAxis: { type: "value", show: false, scale: true },
          series: [{ type: "line", data: w.spark, showSymbol: false, lineStyle: { color: C.ecd, width: 1.5, type: w.ecd_kind === "v" ? "dashed" : "solid" } }] }} />
      )}
      <div className="small" style={{ marginTop: 6 }}>{reasonText(w.note)}</div>
      <div className="muted small" style={{ marginTop: 4 }}>{t("Data terakhir:")}{" "}{ago(w.fresh_min)}{w.stale ? t(" · data offline/upload") : ""}</div>
    </div>
  );
}
