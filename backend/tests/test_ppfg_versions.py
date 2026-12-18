"""Klien 19 Des: PPFG salah perlu dihapus / di-reset. Draft dihapus; approved dibatalkan → versi sebelumnya aktif lagi."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import Column, MetaData, Table, create_engine, select
from sqlalchemy.orm import Session

from app.core.ppfg_input import approve_version, delete_draft, withdraw_version
from app.models import AuditLog, PPFGRow, PPFGVersion


@pytest.fixture()
def db():
    eng = create_engine("sqlite://")
    md = MetaData()               # salinan tabel tanpa foreign key (wells tidak perlu ada)
    for t in (PPFGVersion.__table__, PPFGRow.__table__, AuditLog.__table__):
        Table(t.name, md, *[Column(c.name, c.type, primary_key=c.primary_key, nullable=c.nullable, default=c.default,
                                   server_default=c.server_default) for c in t.columns])
    md.create_all(eng)
    with Session(eng) as s:
        yield s


def _ver(db, n, status="draft"):
    v = PPFGVersion(well_id=1, version=n, status=status, created_by="t", notes="", tvd_datum="RKB",
                    created_at=datetime.now(timezone.utc))
    db.add(v)
    db.flush()
    db.add(PPFGRow(version_id=v.id, md=100.0 * n, tvd=100.0 * n, pp=8.5, sfg=8.0, fg_min=12.0, fg_max=13.0))
    db.flush()
    return v


def test_withdraw_restores_previous_approved(db):
    v1, v2 = _ver(db, 1), _ver(db, 2)
    approve_version(db, v1, "a")
    v1.approved_at -= timedelta(hours=1)
    approve_version(db, v2, "a")
    assert (v1.status, v2.status) == ("superseded", "approved")
    prev = withdraw_version(db, v2, "a", "salah datum")
    assert prev is v1 and (v1.status, v2.status) == ("approved", "withdrawn")
    assert db.scalar(select(PPFGRow).where(PPFGRow.version_id == v2.id)) is not None     # data tetap untuk audit
    assert withdraw_version(db, v1, "a") is None and v1.status == "withdrawn"            # tidak ada versi lain
    with pytest.raises(ValueError):
        withdraw_version(db, v1, "a")


def test_delete_only_draft(db):
    v1, v2 = _ver(db, 1), _ver(db, 2)
    approve_version(db, v1, "a")
    with pytest.raises(ValueError):
        delete_draft(db, v1, "a")
    delete_draft(db, v2, "a")
    db.flush()
    assert db.get(PPFGVersion, v2.id) is None and db.scalar(select(PPFGRow).where(PPFGRow.version_id == v2.id)) is None
    assert [a.action for a in db.scalars(select(AuditLog))][-1] == "ppfg_delete"
