import importlib.util
from pathlib import Path
import pytest
from sqlalchemy import select, insert, inspect, text
from fastapi.testclient import TestClient
from scopeledger.api import create_app
from scopeledger.db import make_engine, users, audit, deployment_settings, database_url
from scopeledger.migrate import upgrade_database
from scopeledger.seed import seed_users

def database(tmp_path):return "sqlite:///"+str(tmp_path/"scope.db")
SECRET="private-test-secret-longer-than-32-characters"

def test_demo_to_private_rejected(tmp_path,monkeypatch):
    url=database(tmp_path)
    with TestClient(create_app(url,demo=True,secret=SECRET,seed=False)) as c:
        assert c.get("/api/health").json()["demo_mode"]
    monkeypatch.setenv("ADMIN_EMAIL","admin@example.test")
    monkeypatch.setenv("ADMIN_PASSWORD","SecureAdminPass123!")
    with pytest.raises(RuntimeError,match="Database mode mismatch"):
        with TestClient(create_app(url,demo=False,secret=SECRET,seed=False)):pass
    with TestClient(create_app(url,demo=True,secret=SECRET,seed=False)) as c:
        assert c.get("/api/health").status_code==200

def test_private_to_demo_rejected(tmp_path,monkeypatch):
    url=database(tmp_path)
    monkeypatch.setenv("ADMIN_EMAIL","admin@example.test")
    monkeypatch.setenv("ADMIN_PASSWORD","SecureAdminPass123!")
    with TestClient(create_app(url,demo=False,secret=SECRET,seed=False)) as c:
        assert c.post("/api/login",json={"email":"admin@scopeledger.local","password":"ScopeDemo!123"}).status_code==401
        assert c.post("/api/login",json={"email":"admin@example.test","password":"SecureAdminPass123!"}).status_code==200
    with pytest.raises(RuntimeError,match="Database mode mismatch"):
        with TestClient(create_app(url,demo=True,secret=SECRET)):pass

def test_legacy_database_adoption_preserves_records_and_audit(tmp_path):
    url=database(tmp_path);engine=make_engine(url)
    path=Path(__file__).resolve().parents[1]/"backend/scopeledger/migrations/versions/0001_legacy.py"
    spec=importlib.util.spec_from_file_location("schema_v1",path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.metadata.create_all(engine)
    with engine.begin() as conn:
        seed_users(conn,True)
        conn.execute(insert(audit).values(tenant="demo-studio",id="legacy-1",timestamp="2026-01-01",actor="system",action="legacy.event",target="legacy",details={}))
    upgrade_database(engine)
    with engine.connect() as conn:
        assert conn.execute(select(audit.c.target)).scalar_one()=="legacy"
        assert len(conn.execute(select(users.c.email)).all())==3
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()=="0002_hardening"
        assert next(c for c in inspect(conn).get_columns("audit") if c["name"]=="target")["type"].length==200
    engine.dispose()
    with TestClient(create_app(url,demo=True,secret=SECRET,seed=False)) as c:
        assert c.post("/api/login",json={"email":"admin@scopeledger.local","password":"ScopeDemo!123"}).status_code==200

def test_legacy_mode_detected_before_seeding(tmp_path,monkeypatch):
    url=database(tmp_path);engine=make_engine(url)
    upgrade_database(engine)
    with engine.begin() as conn:seed_users(conn,True)
    engine.dispose()
    monkeypatch.setenv("ADMIN_EMAIL","admin@example.test")
    monkeypatch.setenv("ADMIN_PASSWORD","SecureAdminPass123!")
    with pytest.raises(RuntimeError,match="Database mode mismatch"):
        with TestClient(create_app(url,demo=False,secret=SECRET)):pass

def test_db_password_reserved_characters(monkeypatch):
    monkeypatch.delenv("DATABASE_URL",raising=False)
    monkeypatch.setenv("DB_HOST","db")
    monkeypatch.setenv("DB_PASSWORD","p@ss:/?#%+123")
    url=database_url()
    assert url.password=="p@ss:/?#%+123" and url.host=="db"

def test_rate_limiter_fails_closed():
    from scopeledger.limits import WindowLimiter
    from fastapi import HTTPException
    limiter=WindowLimiter()
    limiter.check("a",2);limiter.check("a",2)
    with pytest.raises(HTTPException) as e:limiter.check("a",2)
    assert e.value.status_code==429
