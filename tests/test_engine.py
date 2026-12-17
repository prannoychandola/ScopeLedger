import pytest
from scopeledger.engine import expected_charge, reconcile
from scopeledger.intelligence import model_bundle, score_case, investigate

def contract(**kw):
    return dict(id="SOW-1@1",client="Example",project="Migration",service="Engineering",description="cloud engineering integration",rate_cents=10001,effective_from="2026-01-01",effective_to=None,currency="USD",version=1,**kw)
def activity(**kw):
    return {**dict(id="W1",contract_id="SOW-1",service="Engineering",description="Engineering cloud service",date="2026-11-10",minutes=90,approved=1,po_ref="PO-1"),**kw}
def invoice(**kw):
    return {**dict(id="I1",activity_id="W1",period="2026-11",amount_cents=15002,currency="USD",invoice_ref="INV-1"),**kw}

def run(a=None,b=None,c=None):
    return reconcile([contract()] if c is None else c,[activity()] if a is None else a,[invoice()] if b is None else b,"2026-11")

def test_currency_rounding_half_up():assert expected_charge(10001,90)==15002
def test_matched():
    _,summary,flags=run();assert not flags and summary["matched"]==1

@pytest.mark.parametrize("amount,kind,delta",[(10000,"underbilling",5002),(20000,"overbilling",-4998)])
def test_mismatch(amount,kind,delta):
    _,_,f=run(b=[invoice(amount_cents=amount)]);assert f[0]["kind"]==kind and f[0]["delta_cents"]==delta
def test_missing_invoice():
    _,s,f=run(b=[]);assert f[0]["kind"]=="unbilled_work" and s["potential_leakage_cents"]==15002
def test_scope_not_monetized():
    _,s,f=run(a=[activity(service="Other")],b=[]);assert f[0]["kind"]=="scope_review" and f[0]["expected_cents"] is None and s["potential_leakage_cents"]==0
def test_approval_not_monetized():
    _,s,f=run(a=[activity(approved=0)]);assert f[0]["kind"]=="approval_missing" and s["expected_cents"]==0
def test_missing_po():
    _,_,f=run(a=[activity(po_ref=None)]);assert f[0]["kind"]=="purchase_order_missing"
def test_orphan():
    _,_,f=run(a=[]);assert f[0]["kind"]=="orphan_invoice"
def test_currency_mismatch():
    _,_,f=run(b=[invoice(currency="EUR")]);assert f[0]["kind"]=="currency_mismatch"
def test_duplicates():
    _,_,f=run(b=[invoice(),invoice(id="I2")]);assert f[0]["kind"]=="duplicate_invoice"
def test_version_selects_effective_rate():
    old={**contract(),"effective_to":"2026-10-31"};new={**contract(),"id":"SOW-1@2","version":2,"effective_from":"2026-11-01","rate_cents":20000}
    _,s,f=run(c=[old,new],b=[]);assert s["expected_cents"]==30000 and f[0]["evidence"]["contract"]["id"]=="SOW-1@2"
def test_overlap_fails_closed():
    _,_,f=run(c=[contract(),{**contract(),"id":"SOW-1@2"}]);assert f[0]["kind"]=="contract_gap"
def test_missing_rate():
    _,_,f=run(c=[]);assert f[0]["kind"]=="contract_gap"
def test_fingerprint_order_independent():
    a=[activity(),activity(id="W2")];b=[invoice(),invoice(id="I2",activity_id="W2")]
    assert run(a,b)[0]==run(a[::-1],b[::-1])[0]
def test_period_isolation():
    _,s,f=run(a=[activity(date="2026-10-10")],b=[invoice(period="2026-10")]);assert s["activity_count"]==0 and f==[]
def test_model_reproducible_and_bounded():
    _,m=model_bundle()
    assert m["train_records"]==1200 and m["holdout_records"]==400
    assert sum(map(sum,m["confusion_matrix"]))==400
    assert 0<=m["precision"]<=1 and 0<=m["roc_auc"]<=1
    _,_,f=run(b=[]);assert 0<=score_case(f[0])<=100
def test_investigation_evidence_not_invented():
    _,_,f=run(b=[]);r=investigate(f[0],[contract()])
    assert [e["reference"] for e in r["evidence"]]==["W1","SOW-1@1"]
    assert r["candidates"][0]["contract_id"]=="SOW-1@1"
    assert "LangGraph" in r["method"]

def test_unrelated_contract_versions_do_not_change_fingerprint():
    a,b=[activity()],[invoice()]
    c=contract()
    unrelated={**c,"id":"OTHER@1"}
    future={**c,"id":"SOW-1@2","effective_from":"2030-01-01","version":2}
    assert run(a,b,[c])[0]==run(a,b,[c,unrelated,future])[0]

def test_new_effective_and_overlapping_versions_invalidate_fingerprint():
    c={**contract(),"effective_to":"2026-10-31"}
    effective={**contract(),"id":"SOW-1@2","version":2,"effective_from":"2026-11-01"}
    assert run(c=[c])[0]!=run(c=[c,effective])[0]
    overlap={**contract(),"id":"SOW-1@3","version":3}
    assert run(c=[c,effective])[0]!=run(c=[c,effective,overlap])[0]
