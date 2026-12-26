import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { ft, n, toLocalInput, wib } from "../lib/fmt";
import { EChart, Err, Evidence, Level, WellSelect, ZoneTag } from "../components/ui";
import { buildTracks, CHANNELS, type Track } from "../components/tracks";
import { EventPngButton } from "../components/eventPng";
import { t } from "../lib/i18n";

const TRACKS: Track[] = [
  { title: t("Hookload · Torque"), ch: [CHANNELS.hookload, CHANNELS.torque] },
  // klien 27 Des: cek hanging saat sliding — arsir ungu = sliding di dasar
  { title: t("WOB · ROP (arsir = sliding)"), slide: true, ch: [CHANNELS.wob, { ...CHANNELS.rop, max: 100 }] },
  { title: t("SPP · Flow In"), ch: [CHANNELS.spp, CHANNELS.flow_in] },
  { title: t("ECD ⓥ · ECD terukur · MW · FG"), ch: [CHANNELS.ecd_pred, CHANNELS.ecd, CHANNELS.mw, CHANNELS.fg_bit, CHANNELS.lower_bit] },
  { title: t("Flow Out · Active Pit"), ch: [CHANNELS.flow_out_pct, CHANNELS.active_pit] },
  { title: t("Skor risiko gabungan"), ch: [CHANNELS.risk] },
];

const md2 = (a: number | null, b: number | null) => (a == null ? "—" : Math.round(a) === Math.round(b as number) ? ft(a) : `${ft(a)}–${ft(b as number)}`);

/** Ringkasan untuk sumur yang tidak dipantau terus: kejadian (WARNING berdekatan digabung) + zona kedalaman berulang. */
function IncidentSummary({ wellId, onOpen }: { wellId: number; onOpen: (t0: string, t1: string) => void }) {
  const [days, setDays] = useState(3);
  const { data, err, loading } = useFetch<any>(() => api.get(`/wells/${wellId}/incidents`, { days }), [wellId, days]);
  const cur = data && data.days === days && !loading ? data : null;
  const pad = (a: string, b: string) => onOpen(new Date(new Date(a).getTime() - 2 * 3600e3).toISOString(), new Date(new Date(b).getTime() + 3600e3).toISOString());
  return (
    <div className="card" style={{ marginBottom: 12 }}>
      <div className="row">
        <h3 style={{ margin: 0 }}>{t("Ringkasan kejadian")}</h3>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))}>{[1, 3, 7].map((d) => <option key={d} value={d}>{t("{p0} hari terakhir data", { p0: d })}</option>)}</select>
        {loading && <span className="muted small">{t("menghitung…")}</span>}
        {cur && !cur.empty && <span className="small muted">{wib(cur.t0, true)} → {wib(cur.t1, true)} · {t("{p0} indikasi → {p1} WARNING/CRITICAL → {p2} kejadian", { p0: cur.n_all, p1: cur.n_warning, p2: cur.incidents.length })}</span>}
      </div>
      <Err e={err} />
      {cur && !cur.empty && cur.incidents.length === 0 && <div className="muted small" style={{ marginTop: 6 }}>{t("Tidak ada WARNING/CRITICAL pada rentang ini.")}</div>}
      {cur && cur.zones?.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <b className="small">{t("Zona berulang (≥ 2 kejadian)")}</b>
          <table><thead><tr><th>{t("Kedalaman (ft)")}</th><th>{t("Kejadian")}</th><th>{t("Pertama")}</th><th>{t("Terakhir")}</th><th>{t("Indikator")}</th></tr></thead>
            <tbody>{cur.zones.map((z: any, i: number) => (
              <tr key={i} style={{ cursor: "pointer" }} onClick={() => pad(z.first, z.last)}>
                <td className="mono"><b>{md2(z.md_min, z.md_max)}</b></td><td className="mono">{z.n} ({t("{p0} kuat", { p0: z.strong })})</td><td className="mono small">{wib(z.first, true)}</td><td className="mono small">{wib(z.last, true)}</td>
                <td className="small">{z.labels.map((l: string) => t(l)).join(" · ")}</td></tr>))}</tbody></table>
        </div>)}
      {cur && cur.incidents?.length > 0 && (
        <details style={{ marginTop: 8 }} open={!cur.zones.length}>
          <summary className="small">{t("Daftar kejadian")} ({cur.incidents.length})</summary>
          <div style={{ maxHeight: 280, overflow: "auto" }}>
            <table><thead><tr><th>{t("Mulai (WIB)")}</th><th>{t("Selesai")}</th><th>{t("Kedalaman (ft)")}</th><th>{t("Level")}</th><th>{t("Indikator")}</th></tr></thead>
              <tbody>{[...cur.incidents].reverse().map((g: any, i: number) => (
                <tr key={i} style={{ cursor: "pointer" }} onClick={() => pad(g.start, g.end)}>
                  <td className="mono small">{wib(g.start, true)}</td><td className="mono small">{wib(g.end, true)}</td><td className="mono">{md2(g.md_min, g.md_max)}</td>
                  <td><Level v={g.level} /> {g.strong && <span className="chip" title={t("≥ 2 jenis indikator pada waktu dan kedalaman berdekatan")}>{t("kuat")}</span>}</td>
                  <td className="small">{g.labels.map((l: any) => `${t(l.label)}${l.n > 1 ? ` ×${l.n}` : ""}`).join(" · ")}</td></tr>))}</tbody></table>
          </div>
        </details>)}
      <p className="note">{t("Kejadian = WARNING/CRITICAL berjarak ≤ 30 menit di kedalaman berdekatan. Klik baris untuk membuka waktunya di grafik. Ini ringkasan indikasi, bukan kesimpulan penyebab.")}</p>
    </div>
  );
}

export default function AnalisisAnomali() {
  const [lvl, setLvl] = useState<"warn" | "all">("warn");
  const { wellId, well } = useApp();
  const [t0, setT0] = useState(""); const [t1, setT1] = useState("");
  const [cut, setCut] = useState(100); // % dari jendela
  const [applied, setApplied] = useState<{ t0: string; t1: string; cutoff: string | null }>({ t0: "", t1: "", cutoff: null });
  const { data, err, loading } = useFetch<any>(() => (wellId ? api.get(`/wells/${wellId}/anomaly`, { t0: applied.t0, t1: applied.t1, cutoff: applied.cutoff, points: 1500 }) : null), [wellId, applied]);
  useEffect(() => { setApplied({ t0: "", t1: "", cutoff: null }); setT0(""); setT1(""); setCut(100); }, [wellId]);
  useEffect(() => { if (data && !data.empty && !t0) { setT0(toLocalInput(data.t0)); setT1(toLocalInput(data.t1)); } }, [data, t0]);

  const cutIso = useMemo(() => {
    if (!data || data.empty || cut >= 100) return null;
    const a = new Date(data.t0).getTime(), b = new Date(data.t1).getTime();
    return new Date(a + (b - a) * cut / 100).toISOString();
  }, [data, cut]);
  const shown = useMemo(() => (data?.detections || []).filter((d: any) => lvl === "all" || d.level === "WARNING" || d.level === "CRITICAL"), [data, lvl]);
  const open = (a: string, b: string) => { setCut(100); setT0(toLocalInput(a)); setT1(toLocalInput(b)); setApplied({ t0: a, t1: b, cutoff: null }); };
  const option = useMemo(() => {
    if (!data || data.empty) return null;
    const vals = ["ecd", "ecd_pred", "mw", "fg_bit", "lower_bit"].flatMap((k) => (data.seen[k] || []).filter((x: any) => x != null));
    const rng: [number, number] = vals.length ? [Math.floor(Math.min(...vals) - 0.3), Math.ceil(Math.max(...vals) + 0.3)] : [8, 16];
    return buildTracks(data.seen, TRACKS, { marks: shown.map((d: any) => ({ t0: d.start, t1: d.end, label: d.label, level: d.level })), ppgRange: rng, cutoff: data.cutoff, after: data.after });
  }, [data, shown]);
  const ecdv = (data?.detections || []).filter((d: any) => d.detector === "ecdv_spike");

  return (
    <>
      <div className="top"><h1>{t("Analisis Anomali")}</h1><WellSelect /><span className="sp" />{data?.model && <span className="chip">{t("Model:")}{" "}{data.model.name} ({data.model.status})</span>}</div>
      <Err e={err} />
      {wellId && <IncidentSummary key={wellId} wellId={wellId} onOpen={open} />}
      <div className="card" style={{ marginBottom: 12 }}>
        <div className="row">
          <label className="f">{t("Dari (WIB)")}<input type="datetime-local" value={t0} onChange={(e) => setT0(e.target.value)} /></label>
          <label className="f">{t("Sampai (WIB)")}<input type="datetime-local" value={t1} onChange={(e) => setT1(e.target.value)} /></label>
          <label className="f" style={{ flex: 1, minWidth: 260 }}>{t("Cut-off:")}{" "}{cutIso ? wib(cutIso, true) : t("tanpa cut-off (semua data)")}
            <input type="range" min={5} max={100} value={cut} onChange={(e) => setCut(Number(e.target.value))} />
          </label>
          <button className="pri" onClick={() => setApplied({ t0, t1, cutoff: cutIso ? cutIso : null })}>{t("Jalankan")}</button>
          {loading && <span className="muted small">{t("menghitung…")}</span>}
        </div>
        <p className="note">{t("Mode cut-off: engine hanya melihat data ≤ cut-off (tanpa look-ahead). Data setelah cut-off ditampilkan abu-abu untuk verifikasi. Pilih cut-off sebelum event untuk menguji lead time.")}</p>
        {data && !data.empty && <div className="small muted">{t("Data sumur:")}{" "}{wib(data.data_start, true)} → {wib(data.data_end, true)}{" "}{t("· ECD terukur")}{" "}{data.ecd_measured_available ? "tersedia" : <b style={{ color: "#E8710A" }}>{t("tidak ada — hanya ECD ⓥ (estimasi)")}</b>}</div>}
      </div>
      {data?.empty && <div className="card empty">{t("Belum ada data.")}</div>}
      {option && (
        <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) 340px", alignItems: "start" }}>
          <div className="card"><EChart option={option} height={900} /></div>
          <div className="grid">
            <div className="card">
              <h3>{t("Lonjakan ECD ⓥ")}</h3>
              {ecdv.length === 0 ? <div className="muted small">{t("Tidak ada kenaikan mendadak ECD ⓥ pada jendela ini.")}</div> : ecdv.map((d: any, i: number) => (
                <div key={i} className="small" style={{ borderTop: "1px solid #E3E8EE", padding: "6px 0" }}>
                  <Level v={d.level} /> <span className="mono">{wib(d.start)}–{wib(d.end)}</span> · +{n(d.value)}{" "}{t("ppg dari")}{" "}{n(d.baseline)} · {d.state}{d.md ? t(" @{p0} ft", { p0: ft(d.md) }) : ""}
                </div>
              ))}
              <p className="note">{t("Kenaikan ECD ⓥ ≥ 0.2 ppg dalam 10 mnt pada flow stabil = indikasi awal pack-off / hole problem. Diabaikan 10 mnt setelah pompa nyala; disuppress saat pumps off.")}</p>
            </div>
            <div className="card">
              <div className="row"><h3 style={{ margin: 0 }}>{t("Indikator terdeteksi (")}{shown.length}/{data.detections.length})</h3><span className="sp" />
                <select value={lvl} onChange={(e) => setLvl(e.target.value as any)}><option value="warn">{t("WARNING ke atas")}</option><option value="all">{t("Semua level")}</option></select></div>
              {shown.length === 0 && <div className="muted small">{data.detections.length ? t("Tidak ada WARNING/CRITICAL; pilih Semua level untuk melihat ADVISORY.") : t("Tidak ada indikasi pada jendela ini.")}</div>}
              <div style={{ maxHeight: 480, overflow: "auto" }}>
                {shown.map((d: any, i: number) => (
                  <div key={i} className="small" style={{ borderTop: "1px solid #E3E8EE", padding: "6px 0" }}>
                    <div className="row"><Level v={d.level} /><ZoneTag z={d.zone} /><span className="mono">{wib(d.start)}</span><span className="muted">{d.state}</span><span className="sp" /><EventPngButton wellId={wellId} well={well?.name} d={d} /></div>
                    <div><b>{t(d.label)}</b>{d.md ? t(" @{p0} ft", { p0: ft(d.md) }) : ""}</div><Evidence d={d} />
                  </div>
                ))}
              </div>
            </div>
            <div className="card">
              <h3>{t("Event terkonfirmasi & lead time")}</h3>
              {data.lead_times.length === 0 && <div className="muted small">{t("Belum ada event Dikonfirmasi di sumur ini (Riwayat Event).")}</div>}
              {data.lead_times.map((l: any, i: number) => (
                <div key={i} className="small" style={{ borderTop: "1px solid #E3E8EE", padding: "6px 0" }}>
                  <b>{l.event}</b> · {wib(l.onset, true)}<br />
                  {t("Indikasi pertama:")}{" "}{l.first ? t("{p0} ({p1} mnt sebelum)", { p0: wib(l.first), p1: l.first_lead_min }) : "—"}<br />
                  {t("WARNING pertama:")}{" "}{l.warning ? t("{p0} ({p1} mnt sebelum)", { p0: wib(l.warning), p1: l.warning_lead_min }) : "—"}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
