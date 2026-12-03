"""Pipe tally → profil bending, dan ringkasan kejadian berulang."""
import math

import pandas as pd
import pytest

from app.core import incidents as inc
from app.core import tally as tly

COMPS = [{"name": "PDC bit", "od": 6.0, "id": 3.0, "length": 1}, {"name": "Motor", "od": 6.75, "id": 4.5, "length": 29},
         {"name": "6 jts HWDP", "od": 5, "id": 3, "length": 180}, {"name": "6-1/2 Jar", "od": 6.87, "id": 2.75, "length": 20},
         {"name": "5 DP", "od": 5, "id": 4.276, "length": None}]


def sv(dls=5.0, lo=1000, hi=3000):
    md = list(range(lo, hi + 1, 100))
    return pd.DataFrame({"md": md, "inc": [(m - lo) * dls / 100 for m in md], "azi": 90.0})


def test_profile_matches_EI_kappa_and_never_extrapolates():
    c = tly.clean([{"name": "A", "components": COMPS}])[0]["components"]
    p = tly.profile(sv(5.0), c)
    m = lambda o, i: 30e6 * math.pi / 64 * (o ** 4 - i ** 4) * math.radians(5) / 1200 / 12000  # noqa: E731
    r = next(x for x in p["rows"] if x["bit"] == 2000)
    assert r["bha_max"] == pytest.approx(m(6.75, 4.5), abs=0.01) and r["jar"] == pytest.approx(m(6.87, 2.75), abs=0.01)
    assert p["bha_len"] == 30 and (p["jar_from"], p["jar_to"]) == (210, 230)
    near = next(x for x in p["rows"] if x["bit"] == 1020)       # BHA 30 ft belum seluruhnya di bawah survey pertama
    assert near["bha_max"] is None and near["jar"] is None
    assert max(x["bit"] for x in p["rows"]) <= 3000
    with pytest.raises(ValueError):
        tly.profile(sv().head(1), c)


def test_clean_rejects_bad_rows_and_accepts_decimal_comma():
    ok = tly.clean([{"name": "A", "since": "2026-11-29T01:00", "components": [{"name": "x", "od": "6,75", "id": "3", "length": ""}]}])[0]
    assert ok["components"][0]["od"] == 6.75 and ok["since"].endswith("+07:00")
    for bad in ({"od": 3, "id": 5}, {"od": "abc", "id": 1}, {"od": "nan", "id": 1}):
        with pytest.raises(ValueError):
            tly.clean([{"name": "A", "components": [{"name": "x", "length": 1, **bad}]}])
    with pytest.raises(ValueError):                             # hanya baris terakhir boleh tanpa panjang
        tly.clean([{"name": "A", "components": [{**COMPS[0], "length": None}, COMPS[1]]}])
    with pytest.raises(ValueError):
        tly.clean([{"name": "A", "components": COMPS}] * 2)


def test_pick_by_time():
    ts = tly.clean([{"name": "B", "since": "2026-11-29T01:00", "components": COMPS}, {"name": "A", "components": COMPS}])
    assert ts[tly.pick(ts, "2026-11-28T00:00+07:00")]["name"] == "A"
    assert ts[tly.pick(ts, "2026-11-30T00:00+07:00")]["name"] == "B"
    assert tly.pick([], None) is None


def d(t, label, md, level="WARNING", mins=2):
    s = pd.Timestamp(f"2026-11-30T{t}+07:00")
    return {"start": s.isoformat(), "end": (s + pd.Timedelta(minutes=mins)).isoformat(), "label": label, "md": md, "level": level}


def test_incidents_grouped_and_recurring_zone():
    g = inc.group([d("17:33", "SPP", 4883), d("17:34", "Torque", 4881), d("17:40", "Tag", 4880, "ADVISORY"),
                   d("22:00", "SPP", 4885), d("10:00", "SPP", 3000), d("17:35", "SPP", 3500), d("18:00", "Overpull", None)])
    assert [x["n"] for x in g] == [1, 2, 2, 1]                  # 17:35 @3.500 ft kejadian sendiri; md kosong ikut kejadian terdekat
    strong = [x for x in g if x["strong"]]
    assert any(x["md_min"] == 4881 and x["md_max"] == 4883 for x in strong)
    z = inc.zones(g)
    assert len(z) == 1 and z[0]["n"] == 2 and z[0]["md_min"] == 4881 and z[0]["md_max"] == 4885
    assert inc.group([]) == [] and inc.zones([]) == []
