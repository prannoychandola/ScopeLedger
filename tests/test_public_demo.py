from fastapi.testclient import TestClient
from scopeledger.api import create_app

def login(client, role="analyst"):
    r = client.post("/api/login", json={"email": role+"@scopeledger.local", "password":"ScopeDemo!123"})
    assert r.status_code == 200, r.text
    return {"Authorization":"Bearer "+r.json()["token"]}

def test_public_sandbox_workflow_isolation():
    app = create_app(demo=True, secret="test-secret-only", public_sandbox=True)
    with TestClient(app,base_url="https://demo.test") as a:
        b=TestClient(app,base_url="https://demo.test")
        assert a.get("/api/health").json()["public_sandbox"]
        h=login(a); bh=login(b)
        d=a.get("/api/dashboard?period=2026-11",headers=h).json()
        cid=d["cases"][0]["id"]
        assert b.get("/api/dashboard?period=2026-11",headers=h).status_code==401
        assert b.get("/api/cases/"+cid,headers=bh).status_code==404
        assert a.post("/api/cases/"+cid+"/investigate",headers=h).status_code==200
        p="/api/cases/"+cid+"/transition"
        assert a.post(p,headers=h,json={"status":"in_review","revision":1,"comment":"Synthetic test review"}).status_code==200
        r=login(a,"reviewer")
        assert a.post(p,headers=r,json={"status":"confirmed","revision":2,"comment":"Synthetic second role"}).status_code==200
        assert a.get("/api/cases/"+cid,headers=r).json()["status"]=="confirmed"
        assert a.post("/api/users",headers=h,json={}).status_code==403
        assert a.post("/api/import",headers=h,json={}).status_code==403
        assert a.post("/api/login",json={"email":"admin@scopeledger.local","password":"ScopeDemo!123"}).status_code==401
        assert a.post("/api/reconcile",headers=h,json={"period":"2027-01"}).status_code==422
        assert a.post("/api/reconcile",headers=h,json={"period":"2026-11"}).json()["reused"]
        assert b.get("/api/dashboard?period=2026-11",headers=bh).json()["status_counts"].get("confirmed",0)==0
        b.close()
