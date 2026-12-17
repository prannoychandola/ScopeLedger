import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert
from scopeledger.api import create_app
from scopeledger.db import users, contracts, cases
from scopeledger.security import password_hash, issue, subject

@pytest.fixture(scope="module")
def client():
    app=create_app("sqlite:///:memory:",demo=True,secret="test-secret-only")
    with TestClient(app) as c:yield c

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
