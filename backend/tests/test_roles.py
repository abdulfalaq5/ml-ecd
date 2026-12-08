"""Peran Admin/User: hak akses, migrasi peran lama, threshold langsung berlaku."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import AuditLog, Setting, User
from app.routers import auth, settings
from app.security import PERM, ROLES, migrate_roles, require


@pytest.fixture
def db():
    eng = create_engine("sqlite://")
    for m in (User, Setting, AuditLog):
        m.__table__.create(eng)
    with Session(eng) as s:
        yield s


def test_user_permissions():
    assert set(ROLES) == {"admin", "user"}
    assert {p for p, r in PERM.items() if "user" in r} == {"upload", "event_label", "mw_edit", "report", "well_edit"}
    assert all("admin" in r for r in PERM.values())
    u = User(username="u", role="user")
    assert require("upload")(user=u) is u
    for p in ("threshold_edit", "ppfg_approve", "model_train", "users", "report_delete", "well_delete", "upload_other_well"):
        with pytest.raises(HTTPException) as e:
            require(p)(user=u)
        assert e.value.status_code == 403


def test_old_roles_become_user(db):
    db.add_all([User(username=r, role=r, password_hash="x") for r in ("admin", "viewer", "rto", "data_ml")])
    db.commit()
    migrate_roles(db)
    assert {u.username: u.role for u in db.query(User)} == {"admin": "admin", "viewer": "user", "rto": "user", "data_ml": "user"}


def test_threshold_effective_immediately_and_audited(db):
    a = User(username="adm", role="admin")
    r = settings.put("thresholds", settings.ValueIn(value={"advisory_margin": "0.7"}), db, a)
    assert r["value"]["advisory_margin"] == 0.7 and r["updated_by"] == "adm"
    assert "advisory_margin 0.5 → 0.7" in db.query(AuditLog).one().detail
    assert settings.reset("thresholds", db, a)["value"]["advisory_margin"] == 0.5
    for bad in ("abc", "nan"):
        with pytest.raises(HTTPException) as e:
            settings.put("thresholds", settings.ValueIn(value={"advisory_margin": bad}), db, a)
        assert e.value.status_code == 400


def test_last_admin_cannot_be_demoted(db):
    a = User(username="adm", role="admin", password_hash="x", active=True)
    db.add(a)
    db.commit()
    with pytest.raises(HTTPException):
        auth.update_user(a.id, auth.UserIn(username="adm", role="user"), db, a)
    db.add(User(username="adm2", role="admin", password_hash="x", active=True))
    db.commit()
    assert auth.update_user(a.id, auth.UserIn(username="adm", role="user"), db, a)["role"] == "user"


def test_shoes_labels():
    from app.core.wellbore import shoes
    sects = [{"from_md": 0, "hole_size": 12.25, "shoe_md": None}, {"from_md": 630, "hole_size": 8.5, "shoe_md": 630},
             {"from_md": 5354, "hole_size": 8.5, "shoe_md": 5354, "casing_id": 6.276}]
    out = shoes(None, sects, 5354)
    assert [s["label"] for s in out] == ['9-5/8" shoe', '7" shoe']
    geo = {"casings": [{"od": 13.375, "shoe_md": 542.0}]}
    assert [s["label"] for s in shoes(geo, None, 3000)] == ['13-3/8" shoe', "shoe"]


def test_delta_ecd_alert():
    import pandas as pd
    from app.core.alerts import DEFAULT_THRESHOLDS, classify
    idx = pd.date_range("2026-12-01", periods=4, freq="30s", tz="UTC")
    df = pd.DataFrame({"ecd_pred": [10.5, 11.3, 11.3, 11.3], "mw": 10.2, "state": ["CIRC", "CIRC", "CIRC", "STATIC"]}, index=idx)
    out = classify(df, DEFAULT_THRESHOLDS)
    assert out["level"].tolist() == ["NORMAL", "ADVISORY", "ADVISORY", "NORMAL"]   # pompa mati tidak dihitung
    assert out["reason"].iloc[1] == "ΔECD (ECD − MW) > batas"
