import os
import pytest
from sqlalchemy.engine import make_url
from functools import lru_cache
from fastapi.testclient import TestClient
from sqlalchemy import insert
from scopeledger.api import create_app
from scopeledger.db import users, contracts, cases
from scopeledger.security import password_hash, issue, subject

@pytest.fixture(scope="module")
def client():
    url=os.getenv("TEST_DATABASE_URL","sqlite:///:memory:")
    if make_url(url).get_backend_name()=="postgresql" and not make_url(url).database.endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must point to a dedicated disposable *_test database")
    app=create_app(url,demo=True,secret="test-secret-only")
    with TestClient(app) as c:yield c

@lru_cache(maxsize=16)
def auth(c,role="analyst"):
    r=c.post("/api/login",json={"email":role+"@scopeledger.local","password":"ScopeDemo!123"})
    assert r.status_code==200
    return {"Authorization":"Bearer "+r.json()["token"]}

def test_auth_required(client):assert client.get("/api/dashboard",params={"period":"2026-11"}).status_code==401
def test_invalid_login(client):assert client.post("/api/login",json={"email":"analyst@scopeledger.local","password":"bad"}).status_code==401
def test_dashboard(client):
    d=client.get("/api/dashboard?period=2026-11",headers=auth(client)).json()
    assert d["summary"]["activity_count"]==48 and d["summary"]["exception_count"]>0
    assert d["summary"]["potential_leakage_cents"]>0
    assert len(d["history"])==3
def test_idempotent_run(client):
    h=auth(client);a=client.post("/api/reconcile",json={"period":"2026-11"},headers=h).json()
    b=client.post("/api/reconcile",json={"period":"2026-11"},headers=h).json()
    assert a["id"]==b["id"] and b["reused"]
def test_role_and_revision_workflow(client):
    h=auth(client); reviewer=auth(client,"reviewer")
    case=client.get("/api/cases?period=2026-11",headers=h).json()[0]; url="/api/cases/"+case["id"]+"/transition"
    comment="Verified source records."
    assert client.post(url,json={"status":"confirmed","revision":1,"comment":comment},headers=reviewer).status_code==409
    assert client.post(url,json={"status":"in_review","revision":1,"comment":comment},headers=reviewer).status_code==403
    r=client.post(url,json={"status":"in_review","revision":1,"comment":comment},headers=h);assert r.status_code==200
    assert client.post(url,json={"status":"confirmed","revision":1,"comment":comment},headers=reviewer).status_code==409
    assert client.post(url,json={"status":"confirmed","revision":2,"comment":comment},headers=h).status_code==403
    r=client.post(url,json={"status":"confirmed","revision":2,"comment":comment},headers=reviewer);assert r.status_code==200
    assert client.post(url,json={"status":"resolved","revision":3,"comment":comment},headers=reviewer).status_code==422
    r=client.post(url,json={"status":"resolved","revision":3,"comment":comment,"resolution_reference":"CORR-001"},headers=reviewer);assert r.status_code==200
    assert len(client.get("/api/cases/"+case["id"],headers=h).json()["trail"])==3

def test_import_atomic_and_idempotent(client):
    h=auth(client)
    csv="id,contract_id,service,description,date,minutes,approved,po_ref\nNEW-1,SOW-101,Cloud engineering,New record,2026-12-01,60,1,PO-1"
    payload={"dataset":"activities","csv_text":csv}
    assert client.post("/api/import",headers=h,json=payload).json()["inserted"]==1
    assert client.post("/api/import",headers=h,json=payload).json()["unchanged"]==1
    assert client.post("/api/import",headers=h,json={"dataset":"activities","csv_text":csv.replace(",60,",",61,")}).status_code==409
    invalid=csv+"\nNEW-2,SOW-101,Cloud engineering,Valid row,2026-12-01,60,1,PO-1\nNEW-3,SOW-101,Cloud engineering,Invalid row,2026-12-01,-1,1,PO-1"
    assert client.post("/api/import",headers=h,json={"dataset":"activities","csv_text":invalid}).status_code==422
    assert not any(r["id"]=="NEW-2" for r in client.get("/api/data/activities",headers=h).json())
def test_tenant_isolation(client):
    engine=client.app.state.engine
    with engine.begin() as c:
        c.execute(insert(users).values(email="other@example.test",tenant="other",name="Other",role="analyst",password_hash=password_hash("OtherPassword")))
    login=client.post("/api/login",json={"email":"other@example.test","password":"OtherPassword"}).json()
    h={"Authorization":"Bearer "+login["token"]}
    assert client.get("/api/data/contracts",headers=h).json()==[]
    sample=client.get("/api/cases?period=2026-11",headers=auth(client)).json()[0]
    assert client.get("/api/cases/"+sample["id"],headers=h).status_code==404
    assert client.post("/api/cases/"+sample["id"]+"/investigate",headers=h).status_code==404

def test_investigate_endpoint(client):
    h=auth(client);case=client.get("/api/cases?period=2026-11",headers=h).json()[0]
    response=client.post("/api/cases/"+case["id"]+"/investigate",headers=h)
    assert response.status_code==200 and response.json()["evidence"]
def test_csv_export(client):
    r=client.get("/api/export?period=2026-11",headers=auth(client));assert r.status_code==200 and "activity_id" in r.text
def test_model_endpoint(client):
    r=client.get("/api/model",headers=auth(client));assert r.status_code==200 and r.json()["holdout_records"]==400
def test_reviewer_cannot_import(client):
    r=client.post("/api/import",headers=auth(client,"reviewer"),json={"dataset":"activities","csv_text":"fake,header"});assert r.status_code==403
def test_bad_period(client):assert client.get("/api/dashboard?period=2026-13",headers=auth(client)).status_code==422
def test_signature_rejects_tampering():
    from fastapi import HTTPException
    token=issue("test","secret")
    with pytest.raises(HTTPException):subject(token+"x","secret")

def test_admin_can_provision_team_and_analyst_cannot(client):
    payload={"name":"New reviewer","email":"new-reviewer@example.test","role":"reviewer","password":"StrongPassword123!"}
    assert client.post("/api/users",headers=auth(client),json=payload).status_code==403
    admin=auth(client,"admin")
    assert client.post("/api/users",headers=admin,json=payload).status_code==200
    assert client.post("/api/users",headers=admin,json=payload).status_code==409
    assert any(x["email"]==payload["email"] for x in client.get("/api/users",headers=admin).json())
    assert client.post("/api/login",json={"email":payload["email"],"password":payload["password"]}).status_code==200

def test_maximum_audit_target_email(client):
    admin=auth(client,"admin")
    email="a"*64+"@"+"b"*63+"."+"c"*63+"."+"example"
    assert len(email)==200
    r=client.post("/api/users",headers=admin,json={"email":email,"name":"Long email","role":"reviewer","password":"StrongPassword123!"})
    assert r.status_code==200, r.text
    assert any(x["action"]=="user.created" and x["target"]==email for x in client.get("/api/audit",headers=admin).json())

def test_unrelated_import_preserves_current_run_and_reviews(client):
    h=auth(client)
    before=client.get("/api/dashboard?period=2026-11",headers=h).json()
    previous={x["id"]:x["status"] for x in before["cases"]}
    csv="id,client,project,service,description,rate_cents,effective_from,effective_to,currency,version\nSOW-2030@1,Future Client,Future,Engineering,Future work,10000,2030-01-01,,USD,1"
    assert client.post("/api/import",headers=h,json={"dataset":"contracts","csv_text":csv}).status_code==200
    r=client.post("/api/reconcile",headers=h,json={"period":"2026-11"}).json()
    assert r["reused"] and r["id"]==before["run"]["id"]
    after=client.get("/api/dashboard?period=2026-11",headers=h).json()
    assert previous=={x["id"]:x["status"] for x in after["cases"]}

def test_changed_snapshot_carries_only_unchanged_reviews(client):
    h=auth(client)
    cases=client.get("/api/cases?period=2026-11",headers=h).json()
    before=next(x for x in cases if x["status"]=="open" and x["kind"]=="unbilled_work")
    unchanged=next(x for x in cases if x["status"]=="open" and x["id"]!=before["id"])
    for x in (before,unchanged):
        assert client.post("/api/cases/"+x["id"]+"/transition",headers=h,json={"status":"in_review","revision":x["revision"],"comment":"Independent source review."}).status_code==200
    csv=f"id,activity_id,period,amount_cents,currency,invoice_ref\nLATE-TEST,{before['activity_id']},2026-11,1,USD,LATE-INV"
    assert client.post("/api/import",headers=h,json={"dataset":"invoices","csv_text":csv}).status_code==200
    result=client.post("/api/reconcile",headers=h,json={"period":"2026-11"}).json()
    assert not result["reused"] and result["carried_reviews"]>=1
    after=client.get("/api/cases?period=2026-11",headers=h).json()
    carried=next(x for x in after if x["activity_id"]==unchanged["activity_id"])
    changed=next(x for x in after if x["activity_id"]==before["activity_id"])
    assert carried["status"]=="in_review" and carried["assignee"]=="analyst@scopeledger.local"
    assert changed["status"]=="open" and changed["kind"]=="underbilling"
    detail=client.get("/api/cases/"+carried["id"],headers=h).json()
    assert detail["trail"][0]["details"]["previous_case_id"]==unchanged["id"]
    assert client.post("/api/cases/"+unchanged["id"]+"/transition",headers=auth(client,"reviewer"),json={"status":"confirmed","revision":unchanged["revision"]+1,"comment":"Stale snapshot should fail."}).status_code==409

def test_contract_draft_never_auto_imports(client):
    from scopeledger.contract_intelligence import EXAMPLE
    h=auth(client)
    before=client.get("/api/data/contracts",headers=h).json()
    r=client.post("/api/contract-intelligence/extract",headers=h,json={"document":EXAMPLE}).json()
    assert r["fields"]["hourly_rate_usd"]["value"]==12500 and r["review_required"]
    assert client.get("/api/data/contracts",headers=h).json()==before
    assert any(x["action"]=="contract.draft_extracted" for x in client.get("/api/audit",headers=h).json())
    assert client.post("/api/contract-intelligence/extract",headers=auth(client,"reviewer"),json={"document":EXAMPLE}).status_code==403

def test_external_extraction_requires_explicit_permission(client,monkeypatch):
    from scopeledger.contract_intelligence import EXAMPLE
    monkeypatch.setenv("ALLOW_EXTERNAL_CONTRACT_AI","true")
    monkeypatch.setenv("OPENAI_API_KEY","mock-test")
    monkeypatch.setenv("OPENAI_MODEL","mock-model")
    r=client.post("/api/contract-intelligence/extract",headers=auth(client),json={"document":EXAMPLE,"provider":"openai","external_consent":False})
    assert r.status_code==422
