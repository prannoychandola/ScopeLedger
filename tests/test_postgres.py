"""Run against a dedicated, empty PostgreSQL *_test database in the CI service."""
import os
import pytest
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from scopeledger.api import create_app

url=os.getenv("TEST_DATABASE_URL")
pytestmark=pytest.mark.skipif(not url or make_url(url).get_backend_name()!="postgresql",reason="PostgreSQL test service not configured")

def test_serialized_concurrent_contract_imports_and_case_updates():
    assert make_url(url).database.endswith("_test")
    with TestClient(create_app(url,demo=True,secret="postgres-test-secret")) as c:
        h={"Authorization":"Bearer "+c.post("/api/login",json={"email":"analyst@scopeledger.local","password":"ScopeDemo!123"}).json()["token"]}
        header="id,client,project,service,description,rate_cents,effective_from,effective_to,currency,version\n"
        payloads=[header+f"CONCURRENT@{i},Concurrent Client,Project,Engineering,Test,10000,2026-11-01,,USD,{i}" for i in (1,2)]
        with ThreadPoolExecutor(2) as pool:
            result=list(pool.map(lambda payload:c.post("/api/import",headers=h,json={"dataset":"contracts","csv_text":payload}).status_code,payloads))
        assert sorted(result)==[200,422]
        case=next(x for x in c.get("/api/cases?period=2026-11",headers=h).json() if x["status"]=="open")
        def transition(_):
            return c.post("/api/cases/"+case["id"]+"/transition",headers=h,json={"status":"in_review","revision":case["revision"],"comment":"Concurrent review"}).status_code
        with ThreadPoolExecutor(2) as pool:result=list(pool.map(transition,(1,2)))
        assert sorted(result)==[200,409]
