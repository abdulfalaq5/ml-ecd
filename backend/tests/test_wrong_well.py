"""File milik sumur lain ditolak; WID yang hanya nama rig tidak salah menolak."""
from types import SimpleNamespace as NS

import pandas as pd
import pytest

from app.ingest.service import WrongWell, check_well

GW = NS(id=1, name="GW339", aliases=["GW-339"])
B19 = NS(id=15, name="BDSI 19", aliases=["MINA 02222 HZ"])
M2212 = NS(id=24, name="MINAS-2212", aliases=[])
MINA = NS(id=28, name="MINA-2223", aliases=["BDSI-19", "MINA02223"])
WELLS = [GW, B19, M2212, MINA]


def chk(well, header, wid):
    db = NS(scalars=lambda q: [w for w in WELLS if w.id != well.id])
    check_well(db, well, NS(header={"WELL": header} if header else {}, raw=pd.DataFrame({"WID": [wid, wid]})))


def test_other_well_rejected():
    for header, wid in (("", "GW-339"), ("GW-339", "GW-339"), ("BDSI-19/MINAS-2212", "BDSI-19")):
        with pytest.raises(WrongWell):
            chk(MINA, header, wid)


def test_own_well_rig_name_and_unknown_accepted():
    for header, wid in (("BDSI-19/MINA-2223", "BDSI-19"), ("", "BDSI-19"), ("", "MINA02223 (3D-33D)"), ("X-1", "BARU-1"), ("", "-999.25")):
        chk(MINA, header, wid)
    chk(GW, "", "GW-339")
    chk(M2212, "BDSI-19/MINAS-2212", "BDSI-19")   # WID = nama rig/sumur lain, header WELL yang dipakai
