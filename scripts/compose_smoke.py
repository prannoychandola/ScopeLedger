"""Check the actual Docker Compose app and named-volume persistence across a stop/start."""
import json
import sys
import urllib.request
from pathlib import Path

BASE="http://127.0.0.1:8000"
STATE=Path(".compose-smoke-state.json")
def call(path, payload=None,token=None):
    headers={"Content-Type":"application/json"}
    if token:headers["Authorization"]="Bearer "+token
    data=json.dumps(payload).encode() if payload is not None else None
    with urllib.request.urlopen(urllib.request.Request(BASE+path,data=data,headers=headers),timeout=20) as r:
        return json.load(r)
def main():
    assert call("/api/health")["status"]=="ok"
    with urllib.request.urlopen(BASE+"/",timeout=20) as r:assert "ScopeLedger" in r.read().decode()
    token=call("/api/login",{"email":"analyst@scopeledger.local","password":"ScopeDemo!123"})["token"]
    dash=call("/api/dashboard?period=2026-11",token=token)
    assert dash["summary"]["exception_count"]==15
    if sys.argv[1]=="first":
        case=next(x for x in dash["cases"] if x["status"]=="open")
        updated=call("/api/cases/"+case["id"]+"/transition",{"status":"in_review","revision":case["revision"],"comment":"CI persistence test"},token)
        STATE.write_text(json.dumps({"id":updated["id"],"revision":updated["revision"]}))
    else:
        expected=json.loads(STATE.read_text())
        case=call("/api/cases/"+expected["id"],token=token)
        assert case["revision"]==expected["revision"] and case["status"]=="in_review"
        assert any(x["action"]=="case.in_review" for x in case["trail"])
        STATE.unlink()
    print("Compose",sys.argv[1],"verification passed")
if __name__=="__main__":main()
