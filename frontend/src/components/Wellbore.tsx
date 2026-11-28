/** Wellbore geometry (format laporan WBG lapangan): skema sumur + tabel Hole Profile & Tubulars, rathole otomatis. */
import { useRef, useState } from "react";
import { api } from "../lib/api";
import { useFetch } from "../lib/ctx";
import { ft, wib } from "../lib/fmt";
import { t } from "../lib/i18n";
import { Err } from "./ui";

type Hole = { name: string; diameter: number | null; start_md: number; end_md: number };
type Casing = { name: string; od: number; id: number; weight: number | null; grade: string; top_md: number; shoe_md: number };
type Geom = { meta?: Record<string, string>; holes: Hole[]; casings: Casing[] };
type Rathole = { casing: string; hole: string; hole_diameter: number; top_md: number; base_md: number; length_ft: number; significant: boolean };

const FR: Record<string, string> = { "0.125": "1/8", "0.25": "1/4", "0.375": "3/8", "0.5": "1/2", "0.625": "5/8", "0.75": "3/4", "0.875": "7/8" };
export function inch(x?: number | null) {
  if (x == null) return "—";
  const w = Math.floor(x), f = Math.round((x - w) * 1000) / 1000;
  return f < 0.01 ? `${w}"` : FR[String(f)] ? `${w}-${FR[String(f)]}"` : `${x}"`;
}

const C = { hole: "#EADFC8", holeLine: "#B39B73", steel: "#55606B", bore: "#F5F8FB", rat: "#E07A10", ratFill: "#F8D7B4", txt: "#1B2430", mute: "#5B6775" };

/** Skema tidak berskala: tiap interval antar kedalaman kunci mendapat tinggi minimum + porsi √panjang. */
export function WellboreSchematic({ g, ratholes }: { g: Geom; ratholes: Rathole[] }) {
  const holes = g.holes.filter((h) => h.diameter);
  const keys = Array.from(new Set([0, ...g.holes.flatMap((h) => [h.start_md, h.end_md]), ...g.casings.flatMap((c) => [c.top_md, c.shoe_md])]))
    .filter((v) => v != null).sort((a, b) => a - b);
  const H0 = 16, MIN = 18, n = keys.length - 1;
  const H = Math.max(460, MIN * n + 120);
  const sq = keys.slice(1).map((k, i) => Math.sqrt(k - keys[i]));
  const S = sq.reduce((a, b) => a + b, 0) || 1;
  const ys = [H0];
  sq.forEach((s) => ys.push(ys[ys.length - 1] + MIN + (H - MIN * n) * (s / S)));
  const y = (md: number) => {
    let i = keys.findIndex((k) => k >= md);
    if (i <= 0) return ys[Math.max(i, 0)];
    return ys[i - 1] + ((md - keys[i - 1]) / (keys[i] - keys[i - 1] || 1)) * (ys[i] - ys[i - 1]);
  };
  const maxD = Math.max(...holes.map((h) => h.diameter!), ...g.casings.map((c) => c.od), 1);
  const cx = 150, k = 120 / maxD, W = 560;
  const half = (d: number) => (d * k) / 2;
  // label kanan: shoe casing, lubang, rathole; didorong ke bawah agar tidak bertumpuk
  const labels: { y: number; text: string; color?: string; x: number }[] = [];
  holes.forEach((h) => labels.push({ y: (y(h.start_md) + y(h.end_md)) / 2, text: t("{p0} open hole", { p0: inch(h.diameter) }), x: cx + half(h.diameter!) }));
  g.casings.forEach((c) => labels.push({ y: y(c.shoe_md), text: t("{p0} casing @ {p1} ft", { p0: inch(c.od), p1: ft(c.shoe_md) }), x: cx + half(c.od) }));
  ratholes.forEach((r) => labels.push({ y: (y(r.top_md) + y(r.base_md)) / 2, text: t("Rathole {p0} ft", { p0: ft(r.length_ft) }), x: cx + half(r.hole_diameter), color: r.significant ? C.rat : C.mute }));
  labels.sort((a, b) => a.y - b.y);
  let last = -1e9;
  labels.forEach((l) => { l.y = Math.max(l.y, last + 14); last = l.y; });
  const ticks: number[] = [];
  let lt = -1e9;
  keys.forEach((kk) => { if (y(kk) - lt >= 12) { ticks.push(kk); lt = y(kk); } });
  const bottom = Math.max(ys[ys.length - 1], last) + 20;
  return (
    <svg viewBox={`0 0 ${W} ${bottom}`} style={{ width: "100%", maxWidth: W, display: "block" }} role="img" aria-label={t("Skema sumur")}>
      <line x1={58} x2={58} y1={H0} y2={ys[ys.length - 1]} stroke="#D5DCE4" />
      {ticks.map((kk) => (
        <g key={kk}><line x1={54} x2={62} y1={y(kk)} y2={y(kk)} stroke="#AEB9C6" /><text x={50} y={y(kk) + 4} fontSize={10} textAnchor="end" fill={C.mute} fontFamily="var(--mono)">{ft(kk)}</text></g>
      ))}
      <text x={50} y={10} fontSize={10} textAnchor="end" fill={C.mute}>MD ft</text>
      {g.holes.filter((h) => !h.diameter).map((h, i) => (
        <g key={`o${i}`}><rect x={cx - 70} y={y(h.start_md)} width={140} height={y(h.end_md) - y(h.start_md)} fill={/water/i.test(h.name) ? "#D6E6F5" : "#FFFFFF"} stroke="#E3E8EE" strokeDasharray="3 3" />
          <text x={cx - 66} y={y(h.start_md) + 12} fontSize={10} fill={C.mute}>{h.name}</text></g>
      ))}
      {holes.map((h, i) => (
        <rect key={`h${i}`} x={cx - half(h.diameter!)} y={y(h.start_md)} width={2 * half(h.diameter!)} height={y(h.end_md) - y(h.start_md)} fill={C.hole} stroke={C.holeLine} strokeWidth={0.8} />
      ))}
      {ratholes.map((r, i) => (
        <rect key={`r${i}`} x={cx - half(r.hole_diameter)} y={y(r.top_md)} width={2 * half(r.hole_diameter)} height={Math.max(y(r.base_md) - y(r.top_md), 2)}
          fill={r.significant ? C.ratFill : "none"} stroke={r.significant ? C.rat : C.holeLine} strokeWidth={r.significant ? 1.6 : 0.8} strokeDasharray={r.significant ? undefined : "2 2"} />
      ))}
      {[...g.casings].sort((a, b) => b.od - a.od).map((c, i) => {
        const y0 = y(c.top_md), y1 = y(c.shoe_md), o = half(c.od), w = Math.max(half(c.od) - half(c.id), 2.5);
        return (
          <g key={`c${i}`}>
            <rect x={cx - o + w} y={y0} width={2 * (o - w)} height={y1 - y0} fill={C.bore} />
            <rect x={cx - o} y={y0} width={w} height={y1 - y0} fill={C.steel} />
            <rect x={cx + o - w} y={y0} width={w} height={y1 - y0} fill={C.steel} />
            <path d={`M${cx - o - 5},${y1} L${cx - o + w},${y1} L${cx - o + w},${y1 - 7} Z M${cx + o + 5},${y1} L${cx + o - w},${y1} L${cx + o - w},${y1 - 7} Z`} fill={C.steel} />
          </g>
        );
      })}
      {labels.map((l, i) => (
        <g key={`l${i}`}>
          <line x1={l.x + 4} x2={330} y1={l.y} y2={l.y} stroke="#C9D2DC" strokeWidth={0.7} />
          <text x={334} y={l.y + 3.5} fontSize={11} fill={l.color || C.txt}>{l.text}</text>
        </g>
      ))}
      <text x={W - 4} y={bottom - 4} fontSize={9} textAnchor="end" fill={C.mute}>{t("tidak berskala")}</text>
    </svg>
  );
}

const sv = (v: any) => (v == null ? "" : String(v));
const nv = (v: string) => (v.trim() === "" ? null : Number(v));
type HoleS = Record<keyof Hole, string>;
type CasS = Record<keyof Casing, string>;
const H_KEYS: (keyof Hole)[] = ["name", "diameter", "start_md", "end_md"];
const C_KEYS: (keyof Casing)[] = ["name", "od", "id", "weight", "grade", "top_md", "shoe_md"];
const toS = <T extends object>(r: any, ks: (keyof T)[]) => Object.fromEntries(ks.map((k) => [k, sv(r[k])])) as Record<keyof T, string>;

export function WellboreCard({ wellId, canEdit, onSections, onRathole }: {
  wellId: number; canEdit: boolean; onSections: (rows: any[]) => void; onRathole: (r: any) => void;
}) {
  const q = useFetch<any>(() => api.get(`/wells/${wellId}/geometry`), [wellId]);
  const [draft, setDraft] = useState<{ holes: HoleS[]; casings: CasS[]; meta?: any; preview?: any } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const d = q.data;
  const view = draft?.preview || d;
  const g: Geom | null = view?.geometry || null;

  const startEdit = (gg: Geom | null, preview?: any) => setDraft({
    holes: (gg?.holes || [{ name: "", diameter: null, start_md: 0, end_md: 0 } as any]).map((h) => toS<Hole>(h, H_KEYS)),
    casings: (gg?.casings || []).map((c) => toS<Casing>(c, C_KEYS)), meta: gg?.meta, preview,
  });
  const body = () => ({
    meta: draft!.meta || {},
    holes: draft!.holes.filter((h) => h.start_md !== "" || h.end_md !== "").map((h) => ({ name: h.name, diameter: nv(h.diameter), start_md: nv(h.start_md), end_md: nv(h.end_md) })),
    casings: draft!.casings.filter((c) => c.shoe_md !== "" || c.od !== "").map((c) => ({ name: c.name, grade: c.grade, od: nv(c.od), id: nv(c.id), weight: nv(c.weight), top_md: nv(c.top_md), shoe_md: nv(c.shoe_md) })),
  });
  const save = async () => {
    setErr(null);
    try { await api.put(`/wells/${wellId}/geometry`, { geometry: body() }); setDraft(null); setOk(true); q.reload(); setTimeout(() => setOk(false), 2500); }
    catch (e: any) { setErr(e.message); }
  };
  const remove = async () => {
    if (!confirm(t("Hapus wellbore geometry sumur ini? Data section tidak ikut terhapus."))) return;
    try { await api.put(`/wells/${wellId}/geometry`, { geometry: null }); q.reload(); } catch (e: any) { setErr(e.message); }
  };
  const upload = async (fl: FileList | null) => {
    if (!fl?.length) return;
    const fd = new FormData(); fd.append("file", fl[0]); setErr(null);
    try { const r = await api.form(`/wells/${wellId}/geometry/parse`, fd); startEdit(r.geometry, r); }
    catch (e: any) { setErr(e.message); } finally { if (fileRef.current) fileRef.current.value = ""; }
  };
  const setH = (i: number, k: keyof Hole, v: string) => setDraft({ ...draft!, holes: draft!.holes.map((r, j) => (j === i ? { ...r, [k]: v } : r)), preview: undefined });
  const setC = (i: number, k: keyof Casing, v: string) => setDraft({ ...draft!, casings: draft!.casings.map((r, j) => (j === i ? { ...r, [k]: v } : r)), preview: undefined });
  const ed = draft !== null;
  const rh: Rathole[] = view?.ratholes || [];
  const cr = d?.case_rathole;

  return (
    <div style={{ marginTop: 12, borderTop: "1px solid #E3E8EE", paddingTop: 10 }}>
      <div className="row">
        <b className="small">{t("Wellbore geometry")}</b>
        <span className="small muted">{t("Hole Profile + Tubulars (format laporan WBG) · rathole dihitung otomatis")}</span>
        {d?.derived && !ed && <span className="chip" title={t("Belum ada wellbore geometry tersimpan; skema diturunkan dari data section (OD casing perkiraan dari ID, TD dari hole depth terdalam).")}>{t("perkiraan dari data section")}</span>}
        {g?.meta?.["wellbore geometry name"] && !ed && <span className="chip">{g.meta["wellbore geometry name"]}</span>}
        <span className="sp" />
        {ok && <span className="small" style={{ color: "#1E9E5A" }}>{t("tersimpan")}</span>}
        {canEdit && !ed && <>
          <input ref={fileRef} type="file" accept=".xlsx,.xlsm" style={{ display: "none" }} onChange={(e) => upload(e.target.files)} />
          <button onClick={() => fileRef.current?.click()} title={t("Excel laporan Wellbore Geometry: tabel 'Hole Profile' (Section, Diameter, Start MD, End MD) dan 'Tubulars' (Casing String, OD, ID, Linear Wt, Grade, Start MD, End MD)")}>{t("Upload Excel WBG")}</button>
          <button onClick={() => startEdit(g)}>{d?.derived || !g ? t("+ Isi geometry") : t("Ubah geometry")}</button>
          {g && !d?.derived && <button className="danger" onClick={remove}>{t("Hapus")}</button>}
        </>}
      </div>
      <Err e={err || q.err} />
      {draft?.preview && <div className="small" style={{ marginTop: 6, color: "#174C8E" }}>{t("Hasil baca file: periksa tabel di bawah, lalu Simpan geometry.")}</div>}
      {(view?.warnings || []).map((w: string, i: number) => <div key={i} className="small" style={{ color: "#8A4B00", marginTop: 4 }}>⚠ {w}</div>)}
      {!g && !ed ? <div className="small muted" style={{ marginTop: 6 }}>{t("Belum ada wellbore geometry atau data section.")}</div> : (
        <div className="grid" style={{ gridTemplateColumns: "minmax(260px, 420px) minmax(0, 1fr)", gap: 16, alignItems: "start", marginTop: 8 }}>
          <div>{g ? <WellboreSchematic g={g} ratholes={rh} /> : <span className="small muted">{t("skema muncul setelah disimpan")}</span>}</div>
          <div style={{ overflowX: "auto" }}>
            <b className="small">{t("Hole Profile")}</b>
            <table className="plan" style={{ marginTop: 4 }}>
              <thead><tr><th>{t("Section")}</th><th>{t("Diameter (in)")}</th><th>{t("Start MD (ft)")}</th><th>{t("End MD (ft)")}</th><th>{t("Panjang (ft)")}</th>{ed && <th />}</tr></thead>
              <tbody>
                {ed ? draft!.holes.map((h, i) => (
                  <tr key={i}>
                    <td><input value={h.name} onChange={(e) => setH(i, "name", e.target.value)} placeholder='8-1/2" Section' style={{ width: 130 }} /></td>
                    <td><input type="number" step="any" value={h.diameter} onChange={(e) => setH(i, "diameter", e.target.value)} placeholder={t("kosong = air gap")} style={{ width: 80 }} /></td>
                    <td><input type="number" step="any" value={h.start_md} onChange={(e) => setH(i, "start_md", e.target.value)} style={{ width: 80 }} /></td>
                    <td><input type="number" step="any" value={h.end_md} onChange={(e) => setH(i, "end_md", e.target.value)} style={{ width: 80 }} /></td>
                    <td className="mono muted">{h.start_md !== "" && h.end_md !== "" ? ft(Number(h.end_md) - Number(h.start_md)) : ""}</td>
                    <td><button className="danger" onClick={() => setDraft({ ...draft!, holes: draft!.holes.filter((_, j) => j !== i), preview: undefined })}>×</button></td>
                  </tr>
                )) : g!.holes.map((h, i) => (
                  <tr key={i}><td>{h.name}</td><td className="mono">{h.diameter ? inch(h.diameter) : "—"}</td><td className="mono">{ft(h.start_md)}</td><td className="mono">{ft(h.end_md)}</td><td className="mono">{ft(h.end_md - h.start_md)}</td></tr>
                ))}
              </tbody>
            </table>
            {ed && <button style={{ marginTop: 4 }} onClick={() => setDraft({ ...draft!, holes: [...draft!.holes, toS<Hole>({}, H_KEYS)] })}>{t("+ Lubang")}</button>}
            <b className="small" style={{ display: "block", marginTop: 12 }}>{t("Tubulars (casing)")}</b>
            <table className="plan" style={{ marginTop: 4 }}>
              <thead><tr><th>{t("Casing string")}</th><th>{t("OD (in)")}</th><th>{t("ID (in)")}</th><th>{t("Linear wt (lb/ft)")}</th><th>{t("Grade")}</th><th>{t("Start MD (ft)")}</th><th>{t("End / shoe MD (ft)")}</th>{ed && <th />}</tr></thead>
              <tbody>
                {ed ? draft!.casings.map((c, i) => (
                  <tr key={i}>
                    <td><input value={c.name} onChange={(e) => setC(i, "name", e.target.value)} placeholder='9-5/8" Casing' style={{ width: 130 }} /></td>
                    {(["od", "id", "weight"] as const).map((k) => <td key={k}><input type="number" step="any" value={c[k]} onChange={(e) => setC(i, k, e.target.value)} style={{ width: 70 }} /></td>)}
                    <td><input value={c.grade} onChange={(e) => setC(i, "grade", e.target.value)} style={{ width: 60 }} /></td>
                    <td><input type="number" step="any" value={c.top_md} onChange={(e) => setC(i, "top_md", e.target.value)} placeholder="0" style={{ width: 70 }} /></td>
                    <td><input type="number" step="any" value={c.shoe_md} onChange={(e) => setC(i, "shoe_md", e.target.value)} style={{ width: 80 }} /></td>
                    <td><button className="danger" onClick={() => setDraft({ ...draft!, casings: draft!.casings.filter((_, j) => j !== i), preview: undefined })}>×</button></td>
                  </tr>
                )) : g!.casings.length === 0 ? <tr><td colSpan={7} className="muted small">{t("belum ada casing")}</td></tr> : g!.casings.map((c, i) => (
                  <tr key={i}><td>{c.name}</td><td className="mono">{inch(c.od)}</td><td className="mono">{c.id}</td><td className="mono">{c.weight ?? "—"}</td><td>{c.grade || "—"}</td><td className="mono">{ft(c.top_md)}</td><td className="mono">{ft(c.shoe_md)}</td></tr>
                ))}
              </tbody>
            </table>
            {ed && <button style={{ marginTop: 4 }} onClick={() => setDraft({ ...draft!, casings: [...draft!.casings, toS<Casing>({}, C_KEYS)] })}>{t("+ Casing")}</button>}
            {!ed && <>
              <b className="small" style={{ display: "block", marginTop: 12 }}>{t("Rathole (otomatis)")}</b>
              {rh.length === 0 ? <div className="small muted">{t("Tidak ada rathole: semua shoe casing berada di TD lubangnya.")}</div> : (
                <table className="plan" style={{ marginTop: 4 }}>
                  <thead><tr><th>{t("Casing")}</th><th>{t("Lubang")}</th><th>{t("Shoe → TD lubang (ft)")}</th><th>{t("Panjang (ft)")}</th><th /></tr></thead>
                  <tbody>{rh.map((r, i) => (
                    <tr key={i}><td>{r.casing}</td><td>{r.hole}</td><td className="mono">{ft(r.top_md)} → {ft(r.base_md)}</td><td className="mono">{ft(r.length_ft)}</td>
                      <td className="small" style={{ color: r.significant ? "#8A4B00" : undefined }}>{r.significant ? t("≥ {p0} ft: kandidat zona studi rathole", { p0: view?.rathole_min_ft ?? 50 }) : t("normal (shoe track)")}</td></tr>
                  ))}</tbody>
                </table>
              )}
              {cr && !cr.applied && canEdit && (
                <div className="small" style={{ marginTop: 8, padding: "8px 10px", background: "#FFF6EC", border: "1px solid #F3D2AE", borderRadius: 8 }}>
                  {t("Rathole {p0}–{p1} ft ({p2} ft) belum dipakai sebagai zona studi rathole.", { p0: ft(cr.top_md), p1: ft(cr.base_md), p2: ft(cr.length_ft) })}{" "}
                  {cr.since_est ? t("Perkiraan casing di-set dari data: {p0} WIB (cek DDR).", { p0: wib(cr.since_est, true) }) : t("Waktu casing di-set tidak terbaca dari data: isi dari DDR.")}{" "}
                  <button onClick={() => onRathole({ top_md: cr.top_md, base_md: cr.base_md, since: cr.since_est, note: cr.note })}>{t("Pakai sebagai zona rathole")}</button>
                </div>
              )}
              {cr?.applied && <div className="small muted" style={{ marginTop: 6 }}>{t("Zona studi rathole sumur ini sudah sesuai rathole {p0}–{p1} ft.", { p0: ft(cr.top_md), p1: ft(cr.base_md) })}</div>}
              {canEdit && d?.sections_proposal && (
                <div className="row" style={{ marginTop: 10 }}>
                  <button onClick={() => onSections(d.sections_proposal)} title={t("Isi tabel Section & lubang dari geometry ini (shoe & ID casing = casing yang sudah terpasang di atas tiap lubang). PV/YP, string, offset PWD, dan 'berlaku sejak' dari section lama dipertahankan. Tinjau lalu Simpan section.")}>{t("Terapkan ke Section & lubang")}</button>
                </div>
              )}
            </>}
          </div>
        </div>
      )}
      {ed && (
        <div className="row" style={{ marginTop: 8 }}>
          <span className="small muted">{t("Onshore: air gap / water depth boleh tidak diisi (MD dari RKB).")}</span>
          <span className="sp" />
          <button className="pri" onClick={save}>{t("Simpan geometry")}</button><button onClick={() => { setDraft(null); setErr(null); }}>{t("Batal")}</button>
        </div>
      )}
    </div>
  );
}
