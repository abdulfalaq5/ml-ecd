"""DEPTH '.m' berisi ft (BEKA 00257 Rec 04, 9 Des): dibaca ft bila nilai mentahnya cocok dengan kedalaman sumur."""
import pandas as pd

from app.ingest.parser import ParsedTable
from app.ingest.service import _depth_label_check


class _DB:
    def __init__(self, ref):
        self.ref = ref

    def execute(self, *_a, **_k):
        return self

    def scalar(self):
        return self.ref


class _W:
    id = 1


def _pt(md_max, rec=4):
    pt = ParsedTable("rec04.las", "las-navita", "depth", rec, {}, [], pd.DataFrame())
    pt.data = pd.DataFrame({"md": [0.0, md_max / 2, md_max], "mw": [9.0, 9.2, 9.4]})
    pt.index_factor = 3.28084
    return pt


def test_metric_label_with_ft_values_reverted():
    pt = _pt(1780.5 * 3.28084)
    _depth_label_check(_DB(1798.0), _W(), pt)
    assert abs(pt.data["md"].max() - 1780.5) < 0.01
    assert any(n[1] == "Satuan DEPTH salah label" for n in pt.notes)


def test_real_metric_kept():
    pt = _pt(1780.5 * 3.28084)                     # sumur memang 5.842 ft
    _depth_label_check(_DB(5800.0), _W(), pt)
    assert pt.data["md"].max() > 5800
    pt = _pt(1000 * 3.28084, rec=3)                # PPFG tidak dicek
    _depth_label_check(_DB(1000.0), _W(), pt)
    assert pt.data["md"].max() > 3000
