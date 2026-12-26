import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useApp, useFetch } from "../lib/ctx";
import { wib } from "../lib/fmt";
import { Err } from "../components/ui";
import { t } from "../lib/i18n";

const LABELS: Record<string, string> = {
  advisory_margin: t("Advisory bila margin ≤ (ppg)"), warning_margin: t("Warning bila margin ≤ (ppg)"), warning_persist_min: t("Warning bertahan (mnt)"), critical_margin: t("Critical bila margin ≤ (ppg)"),
  ecd_rise_ppg_5min: t("Kenaikan ECD dalam 5 mnt (ppg)"), stale_min: t("Data basi setelah (mnt)"), delta_ecd_ppg: t("ΔECD bila > (ppg)"), steer_margin: t("Koridor steering: batas di bawah FG min (ppg)"), steer_flow_min: t("Koridor: flow minimum lubang kecil, bawah (gpm)"), steer_flow_min_hi: t("Koridor: flow minimum lubang kecil, atas (gpm)"), steer_mw_step: t("Koridor: skenario sloughing MW + (ppg)"), steer_big_hole_in: t("Koridor: lubang besar bila ≥ (in)"), steer_flow_min_big: t("Koridor: flow minimum lubang besar (gpm)"),
  baseline_min: t("Baseline rolling (mnt)"), lag_min: t("Lag baseline (mnt)"), spp_rise_pct: t("Pack-off: SPP naik (%)"), spp_rise_psi: t("Pack-off: SPP naik ≥ (psi dari normal)"), stall_spp_psi: t("Motor stall: SPP melonjak ≥ (psi)"), stall_base_min: t("Motor stall: baseline (mnt)"), stall_wob_klb: t("Motor stall: WOB sebelumnya ≥ (klb)"), stall_wob_drop: t("Motor stall: WOB jatuh < (× sebelumnya)"), stall_offbottom_ft: t("Motor stall: bit dari dasar ≤ (ft)"), stall_repeat_n: t("Motor stall: WARNING bila ≥ n dalam 60 mnt"), hang_wob_klb: t("Hanging: WOB slide ≥ (klb)"), hang_rop_fth: t("Hanging: lubang maju ≤ (ft/jam)"), hang_window_min: t("Hanging: jendela (mnt)"), hang_slide_frac: t("Hanging: porsi slide ≥ (0–1)"), hang_warn_h: t("Hanging: WARNING bila menetap (jam)"), hang_rot_ratio: t("Hanging: WARNING bila < x × ROP rotate"), torque_k: t("Torque spike (× MAD)"), torque_rise_kftlb: t("Torque spike: naik ≥ (kft·lb dari normal)"), overpull_klb: t("Overpull (klb)"),
  tag_wob_klb: t("Tag WOB (klb)"), ecdv_rise_ppg: t("Lonjakan ECD ⓥ (ppg)"), ecdv_window_min: t("… jendela (mnt)"), ecdv_ignore_after_pumps_min: t("Abaikan setelah pompa nyala (mnt)"),
  residual_ppg: t("Residual ECD terukur − ⓥ (ppg)"), loss_flowout_drop_pct: t("Loss: flow out turun (%)"), flowout_min_base_pct: t("Baseline flow out minimum (%)"), flowout_min_change_pct: t("Perubahan flow out minimum (poin %)"), pit_change_bbl: t("Perubahan pit (bbl)"), stationary_min: t("Diam (differential) (mnt)"), min_duration_min: t("Durasi minimum (mnt)"),
};

function SettingCard({ k, title }: { k: string; title: string }) {
  const { can } = useApp();
  const s = useFetch<any>(() => api.get(`/settings/${k}`), [k]);
  const [v, setV] = useState<Record<string, any>>({});
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { if (s.data) setV(s.data.value); }, [s.data]);
  const act = async (fn: () => Promise<any>) => { setMsg(null); try { await fn(); s.reload(); } catch (e: any) { setMsg(e.message); } };
  const d = s.data;
  return (
    <div className="card">
      <h3 style={{ margin: 0 }}>{title}</h3>
      <Err e={msg} />
      <table style={{ marginTop: 8 }}>
        <thead><tr><th>{t("Parameter")}</th><th>{t("Aktif")}</th><th>{t("Default")}</th></tr></thead>
        <tbody>{d && Object.keys(d.defaults).map((key) => (
          <tr key={key}><td className="small">{LABELS[key] || key}</td>
            <td><input type="number" step="any" style={{ width: 100 }} value={v[key] ?? ""} disabled={!can("threshold_edit")} onChange={(e) => setV({ ...v, [key]: e.target.value })} /></td>
            <td className="mono muted">{d.defaults[key]}</td></tr>
        ))}</tbody>
      </table>
      {can("threshold_edit") && <div className="row" style={{ marginTop: 8 }}>
        <button className="pri" onClick={() => act(() => api.put(`/settings/${k}`, { value: v }))}>{t("Simpan")}</button>
        <button onClick={() => confirm(t("Kembalikan semua nilai ke default?")) && act(() => api.post(`/settings/${k}/reset`))}>{t("Reset ke default")}</button>
      </div>}
      <div className="muted small" style={{ marginTop: 6 }}>
        {d?.updated_by ? t("Diubah {p0} · {p1}", { p0: d.updated_by, p1: wib(d.updated_at, true) }) : t("Nilai default")}
        {!can("threshold_edit") && <> · {t("hanya Admin yang dapat mengubah")}</>}
      </div>
    </div>
  );
}

function Users() {
  const u = useFetch<any[]>(() => api.get("/users"), []);
  const roles = useFetch<any[]>(() => api.get("/roles"), []);
  const [f, setF] = useState<any>({ username: "", full_name: "", role: "user", password: "", active: true });
  const [msg, setMsg] = useState<string | null>(null);
  const act = async (fn: () => Promise<any>) => { setMsg(null); try { await fn(); u.reload(); } catch (e: any) { setMsg(e.message); } };
  return (
    <div className="card" style={{ gridColumn: "1 / -1" }}>
      <h3>{t("Akun lokal & peran")}</h3>
      <Err e={msg} />
      <table>
        <thead><tr><th>{t("Username")}</th><th>{t("Nama")}</th><th>{t("Peran")}</th><th>{t("Aktif")}</th><th>{t("Login terakhir")}</th><th></th></tr></thead>
        <tbody>{u.data?.map((x) => (
          <tr key={x.id}><td className="mono">{x.username}</td><td>{x.full_name}</td>
            <td><select value={x.role} onChange={(e) => act(() => api.put(`/users/${x.id}`, { ...x, role: e.target.value, password: "" }))}>{(roles.data || []).map((r: any) => <option key={r.id} value={r.id}>{r.label}</option>)}</select></td>
            <td><input type="checkbox" checked={x.active} onChange={(e) => act(() => api.put(`/users/${x.id}`, { ...x, active: e.target.checked, password: "" }))} /></td>
            <td className="small muted">{wib(x.last_login, true)}</td>
            <td><button onClick={() => { const p = prompt(t("Password baru untuk {p0}", { p0: x.username })); if (p) act(() => api.put(`/users/${x.id}`, { ...x, password: p })); }}>{t("Reset password")}</button></td></tr>
        ))}</tbody>
      </table>
      <div className="row" style={{ marginTop: 10 }}>
        <input placeholder="username" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} />
        <input placeholder={t("nama lengkap")} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
        <select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{(roles.data || []).map((r: any) => <option key={r.id} value={r.id}>{r.label}</option>)}</select>
        <input placeholder={t("password awal")} type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <button className="pri" disabled={!f.username || !f.password} onClick={() => act(() => api.post("/users", f).then(() => setF({ username: "", full_name: "", role: "user", password: "", active: true })))}>{t("+ Akun")}</button>
      </div>
    </div>
  );
}

/** klien 17 Des: logo di pojok judul Casing Readiness & PowerPoint, bisa diganti */
function LogoCard() {
  const { can } = useApp();
  const lg = useFetch<any>(() => api.get("/branding/logo"), []);
  const [msg, setMsg] = useState<string | null>(null);
  const up = async (fl: FileList | null) => {
    if (!fl?.length) return;
    const fd = new FormData(); fd.append("file", fl[0]); setMsg(null);
    try { await api.form("/branding/logo", fd); lg.reload(); setMsg(t("Logo tersimpan.")); } catch (e: any) { setMsg(e.message); }
  };
  const del = async () => { if (!confirm(t("Hapus logo?"))) return; try { await api.del("/branding/logo"); lg.reload(); } catch (e: any) { setMsg(e.message); } };
  return (
    <div className="card">
      <h3>{t("Logo laporan")}</h3>
      <div className="small muted">{t("Tampil di pojok kanan atas judul Wellbore Quality & Casing Readiness dan slide PowerPoint. PNG / JPG, maks. 500 KB.")}</div>
      {lg.data?.data_url ? <div style={{ margin: "8px 0" }}><img src={lg.data.data_url} alt="logo" style={{ maxHeight: 60, maxWidth: 220, objectFit: "contain", border: "1px solid #E1E6EC", padding: 4 }} />
        <div className="small muted">{lg.data.filename} · {lg.data.by} · {wib(lg.data.at, true)}</div></div> : <div className="small" style={{ margin: "8px 0" }}>{t("Belum ada logo.")}</div>}
      {can("threshold_edit") && <div className="row">
        <label className="btn">{lg.data?.data_url ? t("Ganti logo") : t("Upload logo")}<input type="file" accept=".png,.jpg,.jpeg,image/png,image/jpeg" style={{ display: "none" }} onChange={(e) => { up(e.target.files); e.target.value = ""; }} /></label>
        {lg.data?.data_url && <button onClick={del}>{t("Hapus logo")}</button>}
      </div>}
      {msg && <div className="small" style={{ marginTop: 6 }}>{msg}</div>}
    </div>
  );
}

export default function Pengaturan() {
  const { can, user } = useApp();
  const sys = useFetch<any>(() => api.get("/settings/system/info"), []);
  const log = useFetch<any[]>(() => api.get("/settings/audit/log", { limit: 100 }), []);
  const [pw, setPw] = useState({ old: "", new: "" }); const [pwMsg, setPwMsg] = useState<string | null>(null);
  const changePw = async () => { try { await api.post("/auth/password", { old_password: pw.old, new_password: pw.new }); setPwMsg(t("Password diganti.")); setPw({ old: "", new: "" }); } catch (e: any) { setPwMsg(e.message); } };
  return (
    <>
      <div className="top"><h1>{t("Pengaturan")}</h1><span className="muted small">{t("threshold alert & detektor, akun, audit")}</span></div>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", alignItems: "start" }}>
        <SettingCard k="thresholds" title={t("Threshold alert")} />
        <SettingCard k="detectors" title={t("Parameter detektor anomali")} />
        <LogoCard />
        {can("users") && <Users />}
        <div className="card">
          <h3>{t("Akun saya")}</h3>
          <div className="small muted">{user?.username} · {user?.role_label}</div>
          <div className="row" style={{ marginTop: 8 }}>
            <input type="password" placeholder={t("password lama")} value={pw.old} onChange={(e) => setPw({ ...pw, old: e.target.value })} />
            <input type="password" placeholder={t("password baru")} value={pw.new} onChange={(e) => setPw({ ...pw, new: e.target.value })} />
            <button onClick={changePw} disabled={!pw.old || pw.new.length < 8}>{t("Ganti password")}</button>
          </div>
          {pwMsg && <div className="small" style={{ marginTop: 6 }}>{pwMsg}</div>}
          <h3 style={{ marginTop: 14 }}>{t("Sistem")}</h3>
          {sys.data && <table><tbody>{Object.entries(sys.data).map(([k, v]: any) => <tr key={k}><td className="small muted">{k}</td><td className="mono small">{String(v)}</td></tr>)}</tbody></table>}
        </div>
        <div className="card">
          <h3>{t("Audit log")}</h3>
          <div style={{ maxHeight: 380, overflow: "auto" }}>
            <table><tbody>{log.data?.map((r, i) => <tr key={i}><td className="small mono">{wib(r.ts, true)}</td><td className="small">{r.username}</td><td className="small">{r.action}</td><td className="small muted">{r.detail}</td></tr>)}</tbody></table>
          </div>
        </div>
      </div>
    </>
  );
}
