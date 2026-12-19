import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { ft, wib } from "../lib/fmt";
import { Err, HIDDEN_PAGES, Kpi, WellSelect } from "../components/ui";
import { t } from "../lib/i18n";

/** Dashboard Analytics (klien 9 Des): 1. Anomali, 2. Persiapan Running Casing, 3. PWD Blackout untuk satu sumur.
 *  Ringkasan N hari terakhir data; detail di halaman masing-masing. */
export default function Analytics() {
  const { wellId } = useApp();
  const [days, setDays] = useState(3);
  const { data: d, err, loading } = useFetch<any>(() => (wellId ? api.get(`/wells/${wellId}/analytics`, { days }) : null), [wellId, days]);
  const a = d?.anomaly, c = d?.casing, b = d?.blackout;
  return (
    <>
      <div className="top"><h1>{t("Dashboard Analytics")}</h1><WellSelect /><span className="sp" />
        <span className="row small">{t("Periode:")}{[1, 3, 7].map((x) => <button key={x} className={days === x ? "pri" : ""} onClick={() => setDays(x)}>{t("{p0} hari", { p0: x })}</button>)}</span>
      </div>
      <Err e={err} />
      {loading && !d && <p className="muted">{t("memuat…")}</p>}
      {d && <p className="small muted" style={{ marginTop: 0 }}>{d.data_end ? t("{p0} hari terakhir data sumur, sampai {p1} WIB.", { p0: days, p1: wib(d.data_end, true) }) : t("Sumur belum punya data time-based.")}</p>}
      {d && (
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", alignItems: "stretch" }}>
          {!HIDDEN_PAGES.includes("/anomali") && <Card n="1" title={t("Analisis Anomali")} to="/anomali" sub={t("Kejadian WARNING / CRITICAL (indikasi berdekatan digabung) dan zona kedalaman berulang.")}>
            {a?.empty ? <p className="muted small">{t("Tidak ada data di periode ini.")}</p> : <>
              <div className="kpis" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))", marginBottom: 4 }}>
                <Kpi l={t("Kejadian")} v={a.n_incidents} s={t("dari {p0} indikasi", { p0: a.n_all })} />
                <Kpi l="CRITICAL" v={a.n_critical} color={a.n_critical ? "#D63A40" : undefined} />
                <Kpi l={t("Kuat (≥ 2 jenis)")} v={a.n_strong} color={a.n_strong ? "#E07A10" : undefined} />
              </div>
              {a.latest && <p className="small"><b>{t("Terakhir:")}</b>{" "}{wib(a.latest.start, true)} · {a.latest.md_min != null ? `${ft(a.latest.md_min)}${a.latest.md_max !== a.latest.md_min ? `–${ft(a.latest.md_max)}` : ""} ft · ` : ""}{a.latest.labels.map((x: any) => x.label).join(", ")}</p>}
              {a.zones?.length > 0 && <><div className="small" style={{ fontWeight: 600 }}>{t("Zona berulang")}</div>
                <ul className="small" style={{ margin: "2px 0 0", paddingLeft: 18 }}>{a.zones.map((z: any, i: number) => <li key={i}>{ft(z.md_min)}–{ft(z.md_max)} ft · {t("{p0}× kejadian", { p0: z.n })} · {z.labels.slice(0, 3).join(", ")}</li>)}</ul></>}
            </>}
          </Card>}

          <Card n="2" title={t("Wellbore Quality & Casing Readiness")} to="/casing" sub={t("Casing Alert Map: zona bahaya open hole sebelum RIH casing.")}>
            <div className="kpis" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))", marginBottom: 4 }}>
              <Kpi l={t("Open hole")} v={c.open_hole.shoe != null && c.open_hole.td != null ? `${ft(c.open_hole.shoe)}–${ft(c.open_hole.td)}` : "—"} s={c.open_hole.bit ? t("lubang {p0}\" → casing {p1}", { p0: c.open_hole.bit, p1: c.open_hole.casing || "?" }) : t("isi section di Data & Upload")} />
              <Kpi l={t("Peta tersimpan")} v={c.n_maps} />
              <Kpi l={t("OH log")} v={c.n_logs} s="GR / caliper" />
            </div>
            {c.latest ? <>
              <p className="small" style={{ marginBottom: 4 }}><b>{c.latest.title}</b> · {wib(c.latest.updated_at, true)}</p>
              <div className="row" style={{ gap: 4, flexWrap: "wrap" }}>{c.latest.zones.map((z: any, i: number) =>
                <span key={i} className="chip" style={{ borderColor: `#${z.color}`, color: `#${z.color}` }} title={z.has_rec ? t("rekomendasi sudah diisi") : t("rekomendasi belum diisi")}>{i + 1} {z.title} {ft(z.a)}–{ft(z.b)} {z.has_rec ? "✓" : "…"}</span>)}</div>
            </> : <p className="small muted">{t("Belum ada peta tersimpan untuk sumur ini.")}</p>}
            <p className="small muted" style={{ marginBottom: 0 }}>{c.casing_tallies.length ? t("Casing tally: {p0}", { p0: c.casing_tallies.map((x: any) => `${x.name} (${x.n}, ${ft(x.length_ft)} ft)`).join(", ") }) : t("Belum ada casing tally (Data & Upload → Pipe & casing tally).")}</p>
          </Card>

          {!HIDDEN_PAGES.includes("/blackout") && <Card n="3" title={t("PWD Blackout")} to="/blackout" sub={t("ECD terukur (PWD) yang hilang saat pompa hidup; simulasi ECD ⓥ sebagai pengganti di halaman detail.")}>
            {b?.empty ? <p className="muted small">{t("Tidak ada data di periode ini.")}</p> : <>
              <div className="kpis" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))", marginBottom: 4 }}>
                <Kpi l={t("Pompa hidup")} v={`${b.pump_on_h} h`} />
                <Kpi l={t("Tanpa ECD terukur")} v={`${b.missing_h} h`} s={b.pct != null ? t("{p0}% waktu pompa hidup", { p0: b.pct }) : undefined} color={b.pct >= 50 ? "#D63A40" : b.pct >= 10 ? "#E07A10" : undefined} />
                <Kpi l={t("Periode ≥ 10 mnt")} v={b.n_gaps} />
              </div>
              {!b.has_ecd && <p className="small" style={{ color: "#8A4B00" }}>{b.ecd_last_any ? t("Tidak ada ECD terukur di periode ini. ECD terukur terakhir: {p0} WIB (cek upload Rec 02 time-based).", { p0: wib(b.ecd_last_any, true) }) : t("Sumur ini belum punya ECD terukur (Rec 02).")}</p>}
              {b.has_ecd && b.gaps.length > 0 && <><div className="small" style={{ fontWeight: 600 }}>{t("Periode terpanjang")}</div>
                <ul className="small" style={{ margin: "2px 0 0", paddingLeft: 18 }}>{b.gaps.slice(0, 3).map((g: any, i: number) => <li key={i}>{wib(g.start, true)} · {g.minutes} {t("mnt")}{g.md_from != null ? ` · ${ft(g.md_from)}–${ft(g.md_to)} ft` : ""}</li>)}</ul></>}
              {b.has_ecd && !b.gaps.length && <p className="small muted">{t("Tidak ada periode blackout ≥ 10 menit.")}</p>}
            </>}
          </Card>}
        </div>
      )}
    </>
  );
}

function Card({ n, title, sub, to, children }: { n: string; title: string; sub: string; to: string; children: ReactNode }) {
  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div className="row"><span className="chip" style={{ fontWeight: 700 }}>{n}</span><h3 style={{ margin: 0 }}>{title}</h3><span className="sp" /><Link to={to}>{t("Buka →")}</Link></div>
      <div className="small muted">{sub}</div>
      {children}
    </div>
  );
}
