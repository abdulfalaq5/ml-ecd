"""Surge / swab steady-state: kecepatan pipa maksimum per kedalaman (klien 19 Des, Casing Readiness).

Pipa bergerak dengan kecepatan v (ft/menit) memindahkan lumpur ke annulus (closed end: float shoe casing / float valve
di BHA, kasus terburuk; open end / auto-fill: hanya volume baja, di = ID pipa). Debit setara di setiap ruas annulus
(Burkhardt, clinging constant Kc):
    q = v/60 · 2,448 · (d1² − di² + Kc·(d2² − d1²))   gpm; d1 = OD pipa, d2 = lubang / ID casing (in)
Rugi gesek tiap ruas dari `hydraulics.grad` (power-law dari PV/YP, sama dengan ECD Forecast). Tekanan di kedalaman z
= jumlah rugi gesek dari z ke permukaan; di bawah ujung string sama dengan di ujung string.
    surge (RIH):  MW + P(z)/(0,052·TVD) ≤ FG(z) − margin   → kecepatan RIH maksimum
    swab (POOH):  MW − P(z)/(0,052·TVD) ≥ PP(z) + margin   → kecepatan POOH maksimum
Dicari dengan bisection per posisi ujung string. Steady-state: percepatan, gel strength saat mulai bergerak, dan
inersia lumpur tidak dimodelkan. Kecepatan = kecepatan gerak puncak; waktu per joint/stand memakai rata-rata
= puncak / `peak_factor`. Hasil adalah perkiraan untuk ditinjau RTO.
"""
from __future__ import annotations

import numpy as np

from .hydraulics import TJ_LEN_FT, Rheo, grad

DEFAULTS = {
    "kc": 0.45,             # clinging constant (aliran laminar, Burkhardt)
    "surge_margin": 0.2,    # ppg di bawah FG
    "swab_margin": 0.1,     # ppg di atas PP
    "v_cap": 300.0,         # ft/menit; di atas ini dianggap tidak membatasi
    "peak_factor": 1.5,     # kecepatan puncak / rata-rata saat bergerak
    "step_ft": 25.0,        # jarak posisi ujung string
    "casing_closed": 1.0,   # 1 = float shoe tertutup (kasus terburuk); 0 = auto-fill / open end (ID casing)
}
# ID nominal per OD casing (berat WSDP PHR, sama dengan hydraulics.CASING_ID_FOR_HOLE) bila casing tally kosong
CASING_ID_NOM = {20.0: 19.124, 13.375: 12.615, 9.625: 8.921, 7.0: 6.276, 4.5: 4.0}


def _segments(bottom: float, string: tuple, hole: float, casing_id: float, shoe: float) -> list[tuple]:
    """Ruas annulus (atas, bawah, d2, d1, fraksi) untuk string dengan ujung di `bottom`; tool joint = ruas fraksi."""
    out, bot = [], bottom
    for _name, od, length, tj_od, joint in string:
        top = 0.0 if length is None else max(bot - float(length), 0.0)
        f_tj = min(TJ_LEN_FT / joint, 1.0) if tj_od and tj_od > od else 0.0
        for a, b, d2 in ((max(top, shoe), bot, hole), (top, min(bot, shoe), casing_id)):
            if b > a:
                out.append((a, b, d2, od, 1 - f_tj))
                if f_tj:
                    out.append((a, b, d2, tj_od, f_tj))
        bot = top
        if bot <= 0:
            break
    return out


def _pressure(v: float, segs: list[tuple], mw: float, r: Rheo, kc: float, di: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """(kedalaman, tekanan kumulatif psi dari permukaan) di titik batas ruas."""
    edges = sorted({0.0, *(s[0] for s in segs), *(s[1] for s in segs)})
    g = np.zeros(len(edges) - 1)
    for a, b, d2, d1, frac in segs:
        if d2 - d1 <= 0.05:
            continue
        q = v / 60 * 2.448 * (d1 ** 2 - min(di, d1) ** 2 + kc * (d2 ** 2 - d1 ** 2))
        psi_ft = grad(q, d2, d1, mw, r)[0] * frac
        for k in range(len(edges) - 1):
            if edges[k] >= a - 1e-9 and edges[k + 1] <= b + 1e-9:
                g[k] += psi_ft
    cum = np.concatenate([[0.0], np.cumsum(g * np.diff(edges))])
    return np.asarray(edges), cum


def limits(*, shoe: float, td: float, mw: float, r: Rheo, hole: float, casing_id: float, string: tuple,
           z: np.ndarray, tvd: np.ndarray, bound: np.ndarray, mode: str, o: dict | None = None, di: float = 0.0) -> dict:
    """Kecepatan maksimum per posisi ujung string. z/tvd/bound: titik open hole (shoe → TD) dengan batas FG − margin
    (mode 'surge') atau PP + margin (mode 'swab'). Kembali {md, v (None = tidak ada batas), limit_md}."""
    o = {**DEFAULTS, **(o or {})}
    ok = np.isfinite(bound) & (tvd > 0)
    z, tvd, bound = z[ok], tvd[ok], bound[ok]
    sgn = 1.0 if mode == "surge" else -1.0
    pos = np.arange(np.ceil((shoe + o["step_ft"]) / o["step_ft"]) * o["step_ft"], td + 1e-6, o["step_ft"])
    if len(pos) == 0 or pos[-1] < td - 1:
        pos = np.append(pos, td)
    md_out, v_out, at_out = [], [], []
    for D in pos:
        segs = _segments(float(D), string, hole, casing_id, shoe)

        def excess(v):
            e, p = _pressure(v, segs, mw, r, o["kc"], di)
            pz = np.interp(np.minimum(z, D), e, p)
            emw = mw + sgn * pz / (0.052 * tvd)
            x = sgn * (emw - bound)                 # > 0 = melewati batas
            k = int(np.argmax(x))
            return float(x[k]), float(z[k])
        if len(z) == 0:
            md_out.append(float(D)), v_out.append(None), at_out.append(None)
            continue
        x0, at0 = excess(0.0)
        if x0 > 0:                                  # statis sudah melewati batas (alert PPFG terpisah)
            md_out.append(float(D)), v_out.append(0.0), at_out.append(at0)
            continue
        xc, atc = excess(o["v_cap"])
        if xc <= 0:
            md_out.append(float(D)), v_out.append(None), at_out.append(None)
            continue
        lo, hi, at = 0.0, o["v_cap"], atc
        for _ in range(22):
            mid = (lo + hi) / 2
            xm, am = excess(mid)
            if xm > 0:
                hi, at = mid, am
            else:
                lo = mid
        md_out.append(float(D)), v_out.append(round(lo, 1)), at_out.append(at)
    return {"md": md_out, "v": v_out, "limit_md": at_out}


def emw_at(v: float, *, bottom: float, mw: float, r: Rheo, hole: float, casing_id: float, shoe: float, string: tuple,
           tvd: float, kc: float = DEFAULTS["kc"], di: float = 0.0) -> float:
    """Tambahan EMW (ppg) di ujung string untuk kecepatan v (uji & penjelasan)."""
    e, p = _pressure(v, _segments(bottom, string, hole, casing_id, shoe), mw, r, kc, di)
    return float(np.interp(bottom, e, p)) / (0.052 * tvd)


def secs_per(length_ft: float, v_peak: float | None, peak_factor: float = DEFAULTS["peak_factor"]) -> float | None:
    """Detik bergerak per joint / stand bila kecepatan puncak = v_peak (rata-rata = puncak / peak_factor)."""
    if not v_peak or v_peak <= 0:
        return None
    return length_ft / (v_peak / peak_factor) * 60
