import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { ft, LEVEL_COLOR, n as num } from "../lib/fmt";
import { t } from "../lib/i18n";

/** Cek kesiapan training per sumur (klien 12 Des). Dimuat satu per satu: tiap sumur butuh beberapa detik. */
export type Ready = { id: number; name: string; role: string; status: "ready" | "partial" | "blocked"; n_label: number; checks: any[]; quality?: { status: "ok" | "check"; med: number; p5: number; p95: number; notes: any[] } | null; error?: string };
const ST: Record<string, [string, string]> = { ready: [t("Siap"), LEVEL_COLOR.NORMAL], partial: [t("Kurang lengkap"), LEVEL_COLOR.WARNING], blocked: [t("Tidak bisa dipakai"), LEVEL_COLOR.CRITICAL] };

function why(c: any): string {
  const v = c.v || {};
  switch (c.code) {
    case "no_rig": return t("Rec 01 belum ada (flow, SPP, bit depth)");
    case "rig_missing": return t("kanal Rec 01 banyak kosong: {p0}", { p0: v.list });
    case "no_ecd": return t("tidak ada ECD terukur valid dari Rec 02 (PWD)");
    case "no_mw": return t("MW belum ada (Rec 04 atau isian waktu): {p0} titik ECD tidak terpakai", { p0: ft(v.n) });
    case "mw_part": return t("{p0} titik ECD tanpa MW dibuang", { p0: ft(v.n) });
    case "count": return t("hanya {p0} titik siap dilatih", { p0: ft(v.n) });
    case "no_survey": return t("survey (Rec 07) belum ada: inklinasi diisi nilai tengah sumur lain");
    case "survey_short": return t("survey berhenti di {p0} ft, data sampai {p1} ft: TVD dan inklinasi di bawahnya tidak benar", { p0: ft(v.md), p1: ft(v.bit) });
    case "no_hole": return t("ukuran lubang di Section & lubang belum diisi ({p0}% data)", { p0: v.pct });
    case "below_mw": return t("{p0} titik ({p1}%) ECD terukur di bawah MW dibuang: cek MW atau loss", { p0: ft(v.n), p1: v.pct });
    case "depth_jump": return t("{p0} titik dengan bit depth melonjak melewati dasar lubang", { p0: ft(v.n) });
    case "ecd_spike": return t("{p0} titik ({p1}%) ECD melonjak lebih dari 3 ppg di atas MW, sampai {p2} ppg: cek PWD", { p0: ft(v.n), p1: num(v.pct, 1), p2: num(v.max, 1) });
    case "ecd_misread": return t("{p0} titik ({p1}%) ECD salah baca (melonjak sampai {p2} ppg padahal SPP tetap): tidak dipakai untuk training", { p0: ft(v.n), p1: num(v.pct, 1), p2: num(v.max, 1) });
    case "ecd_high": return t("bit {p0}–{p1} ft: ECD {p2} ppg di atas MW, cek MW di mud report", { p0: ft(v.from), p1: ft(v.to), p2: num(v.d, 1) });
    default: return "";
  }
}

export function useReadiness(wells: any[]) {
  // klien 20 Des: sumur shadow / case (sedang di-forecast) ikut dicek kualitasnya, sesudah train / blind; tidak ikut training
  const isTrain = (r: string) => r === "train" || r === "blind";
  const nTrain = wells.filter((w) => isTrain(w.role)).length;
  const ids = [...wells.filter((w) => isTrain(w.role)), ...wells.filter((w) => w.role === "shadow" || w.role === "case")].map((w) => w.id).join(",");
  const [rows, setRows] = useState<Record<number, Ready>>({});
  const [busy, setBusy] = useState(false);
  const run = useRef(0);
  const load = async (force = false) => {
    const me = ++run.current; setBusy(true);
    if (force) setRows({});
    for (const id of ids.split(",").filter(Boolean).map(Number)) {
      let r: Ready;
      try { r = await api.get(`/models/readiness/${id}`, force ? { force: true } : undefined); }
      catch (e: any) { const w = wells.find((x) => x.id === id); r = { id, name: w?.name, role: w?.role, status: "blocked", n_label: 0, checks: [], error: e.message }; }
      if (run.current !== me) return;
      setRows((o) => ({ ...o, [id]: r }));
    }
    setBusy(false);
  };
  useEffect(() => { if (ids) load(); return () => { run.current++; }; }, [ids]); // eslint-disable-line react-hooks/exhaustive-deps
  const total = ids ? ids.split(",").length : 0;
  const list = ids.split(",").filter(Boolean).map((i) => rows[Number(i)]).filter(Boolean);
  // tombol training cukup menunggu sumur train / blind (dicek lebih dulu)
  const busyTrain = busy && list.filter((x) => isTrain(x.role)).length < nTrain;
  return { list, busy, busyTrain, total, reload: () => load(true) };
}

export function ReadinessCard({ r }: { r: ReturnType<typeof useReadiness> }) {
  const tr = (x: Ready) => x.role === "train" || x.role === "blind";
  const cnt = (s: string) => r.list.filter((x) => tr(x) && x.status === s).length;
  const order = { blocked: 0, partial: 1, ready: 2 } as any;
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <div className="row"><h3 style={{ margin: 0 }}>{t("Kesiapan training per sumur")}</h3>
        {Object.entries(ST).map(([k, [l, c]]) => <span key={k} className="chip" style={{ color: c, borderColor: c }}>{l}: {cnt(k)}</span>)}
        <span className="sp" />{r.busy ? <span className="muted small">{t("memeriksa {p0}/{p1} sumur…", { p0: r.list.length, p1: r.total })}</span> : <button onClick={r.reload}>{t("Cek ulang")}</button>}</div>
      <div style={{ overflowX: "auto", marginTop: 8 }}>
        <table><thead><tr><th>{t("Sumur")}</th><th>{t("Peran")}</th><th>{t("Kesiapan")}</th><th>{t("Titik siap dilatih")}</th><th>{t("ECD − MW (ppg)")}</th><th>{t("Kualitas")}</th><th>{t("Yang perlu dilengkapi")}</th><th /></tr></thead>
          <tbody>{[...r.list].sort((a, b) => Number(!tr(a)) - Number(!tr(b)) || order[a.status] - order[b.status]).map((x, k, arr) => {
            const bad = x.checks.filter((c) => c.status !== "ok"), info = x.checks.filter((c) => c.status === "ok" && ["below_mw", "mw_part", "depth_jump"].includes(c.code));
            return (
              <tr key={x.id} style={!tr(x) && (k === 0 || tr(arr[k - 1])) ? { borderTop: "2px solid #9AA5B1" } : undefined}><td>{x.name}</td>
                <td>{x.role}{!tr(x) && <div className="muted small">{t("cek kualitas saja, tidak ikut training")}</div>}</td><td style={{ color: ST[x.status][1], fontWeight: 600, whiteSpace: "nowrap" }}>{ST[x.status][0]}</td><td className="mono">{ft(x.n_label)}</td>
                <td className="mono" style={{ whiteSpace: "nowrap" }} title={t("median (P5 sampai P95)")}>{x.quality ? `${num(x.quality.med)} (${num(x.quality.p5)}…${num(x.quality.p95)})` : "—"}</td>
                <td className="small">{x.quality ? <><b style={{ color: x.quality.status === "check" ? LEVEL_COLOR.WARNING : LEVEL_COLOR.NORMAL }}>{x.quality.status === "check" ? t("Perlu dicek") : t("Wajar")}</b>{x.quality.notes.map((c, i) => <div key={i} className={c.status === "ok" ? "muted" : undefined}>{why(c)}</div>)}</> : "—"}</td>
                <td className="small">{x.error}{bad.map((c) => <div key={c.key}>{c.status === "fail" ? "✕" : "⚠"} {why(c)}</div>)}{info.map((c) => <div key={c.key} className="muted">{why(c)}</div>)}</td>
                <td className="small">{bad.length > 0 && <Link to="/data" state={{ openWell: x.id }}>{t("Lengkapi →")}</Link>}</td></tr>); })}</tbody></table>
      </div>
      <p className="note">{t("Wajib: Rec 01, ECD terukur Rec 02, dan MW. Perlu: survey dan ukuran lubang per section. Tidak dipakai training: PV/YP, wellbore geometry, dan PPFG (hanya untuk ECD Forecast, casing, dan margin). Data yang kosong diisi nilai tengah sumur lain, jadi lengkapi dulu bila bisa.")}</p>
      <p className="note">{t("Sumur shadow dan case (di bawah garis) hanya dicek kualitas data ECD-nya; tidak ikut training dan tidak dihitung di ringkasan di atas.")}</p>
      <p className="note">{t("Kualitas menilai ECD terukur terhadap MW: umumnya 0,3–1,2 ppg di atas MW. Perlu dicek = lonjakan lebih dari 1% titik, atau selisih di atas 1,5 ppg pada suatu selang kedalaman. Selisih tinggi bisa nyata; tanda ini tidak mengubah sumur yang ikut training.")}</p>
    </div>
  );
}
