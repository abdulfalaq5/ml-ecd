import { useState } from "react";
import { api } from "../lib/api";
import { useApp, useFetch, type Well } from "../lib/ctx";
import { dateOnly } from "../lib/fmt";
import { Err } from "./ui";
import { t } from "../lib/i18n";

const ROLE_HINT = "shadow = sumur berjalan, tidak ikut training · train = ikut training · blind = sumur uji tetap · case = studi kasus";

/** Halaman transit Data & Upload (klien 5 Des): pilih rig → pilih / buat sumur, sebelum masuk ke satu sumur.
 *  Rig dan sumur bisa dibuat (Admin & User) dan dihapus beserta datanya (Admin). */
export function RigWells({ onOpen }: { onOpen: (id: number) => void }) {
  const { wells, can, reloadWells } = useApp();
  const rigs = useFetch<any[]>(() => api.get("/rigs"), []);
  const [msg, setMsg] = useState<string | null>(null);
  const [rigName, setRigName] = useState("");
  const [add, setAdd] = useState<Record<string, { name: string; role: string }>>({});
  const [ren, setRen] = useState<{ id: number; name: string } | null>(null);

  const run = async (fn: () => Promise<any>) => {
    setMsg(null);
    try { await fn(); rigs.reload(); await reloadWells(); } catch (e: any) { setMsg(e.message); }
  };
  const createRig = () => run(async () => { await api.post("/rigs", { name: rigName }); setRigName(""); });
  const createWell = (key: string, rigId: number | null) => run(async () => {
    const a = add[key];
    const w = await api.post("/wells", { name: a.name, role: a.role, rig_id: rigId });
    setAdd({ ...add, [key]: { name: "", role: "shadow" } });
    await reloadWells();
    onOpen(w.id);
  });
  const renameRig = () => ren && run(async () => { await api.put(`/rigs/${ren.id}`, { name: ren.name }); setRen(null); });
  const delWell = (w: Well) => {
    const c = prompt(t("Hapus sumur {p0} beserta SEMUA datanya (time/depth, file, MW, PPFG, survey, event, laporan)? Tidak bisa dibatalkan. Ketik nama sumur untuk konfirmasi:", { p0: w.name }));
    if (c === null) return;
    run(() => api.del(`/wells/${w.id}?confirm=${encodeURIComponent(c)}`));
  };
  const delRig = (r: any) => {
    const withWells = r.wells.length > 0 && confirm(t("Rig {p0} punya {p1} sumur ({p2}). OK = hapus sumur-sumur itu juga beserta datanya. Cancel = hapus rig saja, sumurnya tetap ada tanpa rig.", { p0: r.name, p1: r.wells.length, p2: r.wells.join(", ") }));
    const c = prompt(withWells ? t("Hapus rig {p0} DAN {p1} sumurnya beserta semua data? Ketik nama rig untuk konfirmasi:", { p0: r.name, p1: r.wells.length })
      : t("Hapus rig {p0}? Ketik nama rig untuk konfirmasi:", { p0: r.name }));
    if (c === null) return;
    run(() => api.del(`/rigs/${r.id}?confirm=${encodeURIComponent(c)}&with_wells=${withWells}`));
  };

  const groups: { key: string; rig: any | null; wells: Well[] }[] = [
    ...(rigs.data || []).map((r) => ({ key: `r${r.id}`, rig: r, wells: wells.filter((w) => w.rig_id === r.id) })),
    { key: "none", rig: null, wells: wells.filter((w) => !w.rig_id) },
  ];

  return (
    <>
      <div className="card" style={{ marginBottom: 12 }}>
        <div className="row">
          <b>{t("Rig & Sumur")}</b><span className="muted small">{t("Pilih sumur untuk upload dan melihat datanya, atau buat rig / sumur baru.")}</span><span className="sp" />
          {can("well_edit") && <><input placeholder={t("nama rig baru, mis. BDSI 60")} value={rigName} onChange={(e) => setRigName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && rigName && createRig()} /><button onClick={createRig} disabled={!rigName.trim()}>{t("+ Rig")}</button></>}
        </div>
      </div>
      <Err e={msg || rigs.err} />
      {groups.map(({ key, rig, wells: ws }) => (rig || ws.length > 0 || can("well_edit")) && (
        <div key={key} className="card" style={{ marginBottom: 12 }}>
          <div className="row" style={{ marginBottom: 8 }}>
            {ren && rig && ren.id === rig.id
              ? <><input value={ren.name} onChange={(e) => setRen({ ...ren, name: e.target.value })} /><button className="pri" onClick={renameRig}>{t("Simpan")}</button><button onClick={() => setRen(null)}>{t("Batal")}</button></>
              : <b style={{ fontSize: 16 }}>{rig ? rig.name : t("Tanpa rig")}</b>}
            <span className="muted small">{t("{p0} sumur", { p0: ws.length })}</span><span className="sp" />
            {rig && can("well_edit") && !ren && <button onClick={() => setRen({ id: rig.id, name: rig.name })}>{t("Ganti nama")}</button>}
            {rig && can("well_delete") && <button className="danger" onClick={() => delRig(rig)}>{t("Hapus rig")}</button>}
          </div>
          {ws.length > 0 && (
            <table>
              <thead><tr><th>{t("Sumur")}</th><th>{t("Peran")}</th><th>{t("Data")}</th><th /></tr></thead>
              <tbody>{ws.map((w) => (
                <tr key={w.id}>
                  <td><a href="#" onClick={(e) => { e.preventDefault(); onOpen(w.id); }}><b>{w.name}</b></a></td>
                  <td><span className="chip">{w.role}</span></td>
                  <td className="small muted">{w.data_start ? `${dateOnly(w.data_start)} → ${dateOnly(w.data_end)}` : t("belum ada data")}</td>
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    <button className="pri" onClick={() => onOpen(w.id)}>{t("Buka")}</button>{" "}
                    {can("well_delete") && <button className="danger" onClick={() => delWell(w)}>{t("Hapus")}</button>}
                  </td>
                </tr>))}
              </tbody>
            </table>)}
          {can("well_edit") && (
            <div className="row" style={{ marginTop: 8 }}>
              <input placeholder={rig ? t("nama sumur baru di {p0}, mis. GW335", { p0: rig.name }) : t("nama sumur baru")} style={{ minWidth: 240 }}
                value={add[key]?.name ?? ""} onChange={(e) => setAdd({ ...add, [key]: { role: add[key]?.role ?? "shadow", name: e.target.value } })} />
              <select value={add[key]?.role ?? "shadow"} title={t(ROLE_HINT)} onChange={(e) => setAdd({ ...add, [key]: { name: add[key]?.name ?? "", role: e.target.value } })}>
                <option value="shadow">{t("shadow (sumur berjalan)")}</option><option value="train">{t("train")}</option><option value="blind">{t("blind")}</option><option value="case">{t("case")}</option>
              </select>
              <button onClick={() => createWell(key, rig?.id ?? null)} disabled={!add[key]?.name?.trim()}>{t("+ Sumur")}</button>
            </div>)}
        </div>
      ))}
    </>
  );
}
