import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useFetch } from "../lib/ctx";
import { ft, toLocalInput } from "../lib/fmt";
import { Err } from "./ui";
import { t } from "../lib/i18n";

/** Pipe / BHA tally dan casing tally per sumur (klien 9 Des: "dimana upload pipe BHA tally, casing tally").
 *  Upload file Excel / CSV → usulan dibaca server → ditinjau di tabel → Simpan tally. Bisa juga isi / tempel manual.
 *  Pipe tally dipakai kolom Bending (Trip Performance) dan bisa dipilih sebagai string di Section & lubang (Ramalan ECD);
 *  casing tally dipakai di Persiapan Running Casing. */

type TRow = { name: string; od: string; id: string; ppf: string; length: string };
type Tally = { name: string; kind: "drill" | "casing"; since: string; note: string; rows: TRow[]; warnings?: string[] };
const emptyRow = (): TRow => ({ name: "", od: "", id: "", ppf: "", length: "" });
const COLS: (keyof TRow)[] = ["name", "od", "id", "ppf", "length"];
const s = (v: any) => (v == null ? "" : String(v));
const fromApi = (x: any): Tally => ({ name: x.name, kind: x.kind || "drill", since: x.since ? toLocalInput(x.since) : "", note: x.note || "", warnings: x.warnings,
  rows: x.components.map((c: any) => ({ name: c.name, od: s(c.od), id: s(c.id), ppf: s(c.ppf), length: s(c.length) })) });
export const KIND_LABEL: Record<string, string> = { drill: "Pipe / BHA", casing: "Casing" };

export function TallyEditor({ wellId, onSaved, kind }: { wellId: number; onSaved: () => void; kind?: "drill" | "casing" }) {
  const q = useFetch<any>(() => api.get(`/wells/${wellId}/tallies`), [wellId]);
  const [list, setList] = useState<Tally[] | null>(null);
  const [sel, setSel] = useState(0);
  const [msg, setMsg] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (q.data) { setList((q.data.tallies || []).map(fromApi)); setDirty(false); } }, [q.data]);
  if (!list) return <Err e={q.err} />;
  const shown = list.map((x, i) => [x, i] as const).filter(([x]) => !kind || x.kind === kind);
  const cur = list[sel] && (!kind || list[sel].kind === kind) ? list[sel] : shown[0]?.[0];
  const curIdx = cur ? list.indexOf(cur) : -1;
  const set = (l: Tally[]) => { setList(l); setDirty(true); };
  const upd = (p: Partial<Tally>) => set(list.map((x, i) => (i === curIdx ? { ...x, ...p } : x)));
  const paste = (e: any, ri: number, ci: number) => {
    const txt: string = e.clipboardData.getData("text");
    if (!/[\t\n]/.test(txt.trim())) return;
    e.preventDefault();
    const rows = cur.rows.map((r) => ({ ...r }));
    txt.replace(/\r/g, "").replace(/\n+$/, "").split("\n").forEach((ln, i) => {
      while (rows.length <= ri + i) rows.push(emptyRow());
      ln.split("\t").forEach((v, j) => { const k = COLS[ci + j]; if (k) rows[ri + i][k] = v.trim(); });
    });
    upd({ rows });
  };
  const upload = async (fl: FileList | null) => {
    if (!fl?.length) return;
    setMsg(null); setBusy(true);
    try {
      const add: Tally[] = [];
      for (const f of Array.from(fl)) {
        const fd = new FormData(); fd.append("file", f);
        const r = await api.form(`/wells/${wellId}/tallies/parse`, fd);
        add.push(...r.tallies.map(fromApi));
      }
      const names = new Set(list.map((x) => x.name));
      add.forEach((x) => { let nm = x.name, k = 2; while (names.has(nm)) nm = `${x.name} (${k++})`; x.name = nm; names.add(nm); });
      set([...list, ...add]); setSel(list.length);
    } catch (e: any) { setMsg(e.message); }
    setBusy(false); if (fileRef.current) fileRef.current.value = "";
  };
  const save = async () => {
    setMsg(null);
    try {
      await api.put(`/wells/${wellId}/tallies`, { tallies: list.map((x) => ({ name: x.name, kind: x.kind, since: x.since || null, note: x.note,
        components: x.rows.filter((r) => COLS.some((k) => r[k] !== "")).map((r) => ({ ...r })) })) });
      setOk(true); setTimeout(() => setOk(false), 2500); q.reload(); onSaved();
    } catch (e: any) { setMsg(e.message); }
  };
  const head: Record<string, string> = { name: t("Komponen"), od: "OD (in)", id: "ID (in)", ppf: t("Berat (lb/ft)"), length: t("Panjang (ft)") };
  const total = cur ? cur.rows.reduce((a, r) => a + (Number(r.length) || 0), 0) : 0;
  return (
    <div style={{ border: "1px solid #D8DEE6", borderRadius: 6, padding: 10, marginTop: 8 }}>
      <div className="row" style={{ flexWrap: "wrap" }}>
        <b className="small">{kind === "casing" ? t("Casing tally") : kind === "drill" ? t("Pipe tally") : t("Pipe & casing tally")}</b>
        {shown.length > 0 && <select value={curIdx} onChange={(e) => setSel(Number(e.target.value))}>{shown.map(([x, i]) => <option key={i} value={i}>{x.name || t("(tanpa nama)")} · {t(KIND_LABEL[x.kind])}</option>)}</select>}
        <input ref={fileRef} type="file" multiple accept=".xlsx,.xlsm,.xls,.csv" style={{ display: "none" }} onChange={(e) => upload(e.target.files)} />
        <button onClick={() => fileRef.current?.click()} disabled={busy}>{busy ? t("membaca…") : t("Upload file tally")}</button>
        <button onClick={() => { set([...list, { name: kind === "casing" ? `Casing #${list.length + 1}` : `BHA #${list.length + 1}`, kind: kind || "drill", since: "", note: "", rows: [emptyRow()] }]); setSel(list.length); }}>{t("+ Tally manual")}</button>
        {cur && <button className="danger" onClick={() => { set(list.filter((_, i) => i !== curIdx)); setSel(0); }}>{t("Hapus tally")}</button>}
        <span className="sp" />{ok && <span className="small" style={{ color: "#1E9E5A" }}>{t("tersimpan")}</span>}
        {dirty && <span className="small" style={{ color: "#B26B00" }}>{t("belum disimpan")}</span>}
        <button className="pri" onClick={save}>{t("Simpan tally")}</button>
      </div>
      <Err e={msg} />
      <p className="note">{t("Upload Excel (.xlsx / .xls) / CSV dari lapangan, termasuk format driller's tally (Pipe Data Section + Run / Jnt # / Description / Jnt Length): kolom dikenali dari judulnya, OD / ID / berat diambil dari kolomnya, tabel Pipe Data, atau ukuran di deskripsi. Lembar untuk sumur lain di file yang sama dilewati. Satuan meter dikonversi ke ft. Hasil baca masih bisa diubah sebelum disimpan.")}</p>
      {cur && <>
        {cur.warnings?.length ? <div className="small" style={{ color: "#8A4B00" }}>{cur.warnings.map((w, i) => <div key={i}>⚠ {w}</div>)}</div> : null}
        <div className="row" style={{ marginTop: 6, flexWrap: "wrap" }}>
          <label className="f">{t("Nama")}<input value={cur.name} onChange={(e) => upd({ name: e.target.value })} /></label>
          <label className="f">{t("Jenis")}<select value={cur.kind} onChange={(e) => upd({ kind: e.target.value as any })}><option value="drill">{t("Pipe / BHA")}</option><option value="casing">{t("Casing")}</option></select></label>
          <label className="f">{t("Berlaku sejak (WIB, opsional)")}<input type="datetime-local" value={cur.since} onChange={(e) => upd({ since: e.target.value })} /></label>
          <label className="f" style={{ flex: 1 }}>{t("Keterangan")}<input value={cur.note} onChange={(e) => upd({ note: e.target.value })} /></label>
        </div>
        <p className="note">{cur.kind === "casing"
          ? t("Urut dari shoe ke atas (float shoe, joint 1, float collar, …). Dipakai di Persiapan Running Casing.")
          : t("Urut dari bit ke atas. Panjang baris terakhir boleh kosong = sampai permukaan. Nama yang memuat HWDP / DP / casing menandai akhir BHA bawah; nama yang memuat Jar diplot sebagai jar. Bisa dipilih sebagai string di Section & lubang (Ramalan ECD).")}
          {" "}{t("{p0} baris · total {p1} ft.", { p0: cur.rows.length, p1: ft(total) })}</p>
        <div style={{ overflow: "auto", maxHeight: 360 }}>
          <table className="plan"><thead><tr><th>#</th>{COLS.map((k) => <th key={k}>{head[k]}</th>)}<th /></tr></thead>
            <tbody>{cur.rows.map((r, i) => <tr key={i}><td className="muted small">{i + 1}</td>{COLS.map((k, j) => <td key={k}><input value={r[k]} style={{ width: k === "name" ? 220 : 80 }} onPaste={(e) => paste(e, i, j)}
              onChange={(e) => upd({ rows: cur.rows.map((x, m) => (m === i ? { ...x, [k]: e.target.value } : x)) })} /></td>)}
              <td><button className="danger" onClick={() => upd({ rows: cur.rows.filter((_, m) => m !== i) })}>×</button></td></tr>)}</tbody></table>
        </div>
        <button style={{ marginTop: 6 }} onClick={() => upd({ rows: [...cur.rows, emptyRow()] })}>{t("+ Baris")}</button>
      </>}
    </div>
  );
}

/** Kartu di Data & Upload: ringkasan tally sumur + editor. */
export function TallyCard({ wellId, canEdit, onSaved }: { wellId: number; canEdit: boolean; onSaved: () => void }) {
  const q = useFetch<any>(() => api.get(`/wells/${wellId}/tallies`), [wellId]);
  const [open, setOpen] = useState(false);
  const ts: any[] = q.data?.tallies || [];
  return (
    <div style={{ marginTop: 12, borderTop: "1px solid #E3E8EE", paddingTop: 10 }}>
      <div className="row">
        <b className="small">{t("Pipe & casing tally")}</b>
        <span className="small muted">{ts.length ? ts.map((x) => `${x.name} (${t(KIND_LABEL[x.kind || "drill"])}, ${x.components.length} ${t("baris")})`).join(" · ") : t("belum ada tally")}</span>
        <span className="sp" />
        {canEdit && <button onClick={() => setOpen((x) => !x)}>{open ? t("Tutup") : ts.length ? t("Ubah / upload tally") : t("+ Upload tally")}</button>}
      </div>
      {open && <TallyEditor wellId={wellId} onSaved={() => { q.reload(); onSaved(); }} />}
    </div>
  );
}
