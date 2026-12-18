"""Klien 19 Des: model surge / swab di Casing Readiness."""
import numpy as np
import pandas as pd

from app.core import casing_map as cm
from app.core import hydraulics as hy
from app.core import surge as sg

R = hy.Rheo(15, 15)
CAS = (("7in", 7.0, None, None, 40.0),)


def _emw(v, **kw):
    a = dict(bottom=5000, mw=9.8, r=R, hole=8.5, casing_id=8.921, shoe=1800, string=CAS, tvd=2200)
    a.update(kw)
    return sg.emw_at(v, **a)


def test_surge_grows_with_speed_and_auto_fill_is_lower():
    e = [_emw(v) for v in (0, 30, 60, 90)]
    assert e[0] == 0 and e[1] < e[2] < e[3]
    assert _emw(60, di=6.276) < 0.6 * _emw(60)              # auto-fill: hanya volume baja (clinging tetap)
    assert _emw(60, hole=12.25, casing_id=12.615) < 0.3 * _emw(60)   # celah lebar → surge kecil


def test_limit_speed_meets_fg_margin():
    d = np.arange(1802, 5001, 2.0)
    tv = np.interp(d, [0, 1800, 5000], [0, 1500, 2200])
    bound = np.full(len(d), 10.8)
    r = sg.limits(shoe=1800, td=5000, mw=9.8, r=R, hole=8.5, casing_id=8.921, string=CAS, z=d, tvd=tv, bound=bound, mode="surge")
    v = r["v"][-1]
    assert 0 < v < 300 and r["limit_md"][-1] == 5000
    assert _emw(v) <= 1.0 + 1e-3 and _emw(v * 1.05) > 1.0                 # tepat di batas FG − margin
    vs = [x for x in r["v"] if x is not None]
    assert all(a >= b - 1e-6 for a, b in zip(vs, vs[1:]))                   # makin dalam makin pelan


def test_casing_map_surge_alert_with_thin_fg():
    md = np.arange(0, 6001, 100.0)
    sv = pd.DataFrame({"md": md, "inc": np.clip((md - 1500) / 40, 0, 85), "azi": 90.0})
    ppfg = pd.DataFrame({"md": md, "tvd": md, "pp": 8.4, "sfg": 8.0, "fg_min": 10.6, "fg_max": 12.0, "formation": None})
    _name, st = hy.string_for_hole(8.5)
    si = {"rheo": hy.Rheo(11, 23), "rheo_src": "section", "casing_id": 8.835, "casing_od": 7.0, "casing_label": '7"',
          "string": st, "string_name": _name}
    out = cm.analyze(shoe=1780, td=5700, bit=8.5, mw=9.8, survey=sv, ppfg=ppfg, drill=None, log=None, detections=[], wiper=[],
                     surge_in=si)
    sgt = out["tracks"]["surge"]
    assert sgt["rih"] and sgt["pooh"] and out["stats"]["rih_min"]["v"] < 60
    z = [x for x in out["zones"] if x["type"] == "surge"]
    assert z and "ft/menit" in z[0]["desc"] and "detik per joint" in z[0]["rec"]
    # tanpa surge_in: tidak ada track / alert surge
    out2 = cm.analyze(shoe=1780, td=5700, bit=8.5, mw=9.8, survey=sv, ppfg=ppfg, drill=None, log=None, detections=[], wiper=[])
    assert "surge" not in out2["tracks"] and not [x for x in out2["zones"] if x["type"] in ("surge", "swab")]
