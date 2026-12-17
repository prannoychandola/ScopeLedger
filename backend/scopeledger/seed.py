from datetime import datetime, timezone
from sqlalchemy import select, insert
from .db import users, contracts, activities, invoices
from .security import password_hash
from .engine import expected_charge

DEMO_TENANT="demo-studio"
def now(): return datetime.now(timezone.utc).isoformat(timespec="microseconds")

def seed_users(conn, demo=True, email=None, password=None):
    if demo:
        identities=[("analyst@scopeledger.local","Alex Morgan","analyst","ScopeDemo!123"),
            ("reviewer@scopeledger.local","Sam Rivera","reviewer","ScopeDemo!123"),
            ("admin@scopeledger.local","Taylor Brooks","admin","ScopeDemo!123")]
    else:
        identities=[(email,"Administrator","admin",password)]
    for email,name,role,pw in identities:
        if not conn.execute(select(users.c.email).where(users.c.email==email)).first():
            conn.execute(insert(users).values(email=email,tenant=DEMO_TENANT if demo else "workspace",name=name,role=role,password_hash=password_hash(pw)))

def seed_data(conn):
    tenant=DEMO_TENANT
    if conn.execute(select(contracts.c.id).where(contracts.c.tenant==tenant)).first(): return
    specs=[
        ("SOW-101","Vertex Systems","Cloud migration","Cloud engineering",14500,"Cloud migration, infrastructure engineering, deployment automation"),
        ("SOW-102","Meridian Health","Data platform","Data engineering",12500,"Data pipeline, ETL, warehouse integration and data modelling"),
        ("SOW-103","Northstar Retail","Commerce modernization","Backend development",11000,"Backend APIs, integrations, payment workflows and performance testing"),
        ("SOW-104","Arcwell Financial","Managed operations","Support engineering",8500,"Incident triage, support tickets, monitoring and operational support"),
        ("SOW-105","Aster Labs","Analytics platform","ML engineering",15500,"Machine learning models, evaluation, feature engineering and monitoring"),
        ("SOW-106","Orbit Digital","Web experience","Frontend development",9500,"UI components, React development, accessibility and integration")]
    cs=[]
    for id,client,project,service,rate,desc in specs:
        cs.append(dict(tenant=tenant,id=id+"@1",client=client,project=project,service=service,description=desc,
            rate_cents=rate,effective_from="2026-09-01",effective_to=None,currency="USD",version=1))
    conn.execute(insert(contracts),cs)
    aa=[]; ii=[]
    for m,period in enumerate(["2026-09","2026-10","2026-11"]):
        for j,c in enumerate(cs):
            for k in range(8):
                n=j*8+k; id=f"WORK-{period[-2:]}-{n+101}"
                minutes=120+((j*71+k*47+m*19)%360)
                approved=1; service=c["service"]; po=f"PO-{j+201}"
                if n in (13,29) and m==2: service="Additional integration development"
                if n==21 and m==2: approved=0
                if n==38 and m==2: po=None
                aa.append(dict(tenant=tenant,id=id,contract_id=c["id"].split("@")[0],service=service,description=service+" — delivery work item "+str(n+1),
                    date=f"{period}-{(k*3+j)%27+1:02}",minutes=minutes,approved=approved,po_ref=po))
                expected=expected_charge(c["rate_cents"],minutes)
                if n in ([1,12,24,40] if m==2 else [3,14] if m==1 else [7]): continue
                paid=expected
                if n in ([5,18,33,44] if m==2 else [15,36] if m==1 else [3]): paid=round(expected*.65)
                if n in ([9,35] if m==2 else [22]): paid=round(expected*1.2)
                if n==13 and m==2: continue
                ii.append(dict(tenant=tenant,id="LINE-"+id,activity_id=id,period=period,amount_cents=paid,currency="USD",invoice_ref=f"INV-{period[-2:]}-{n+201}"))
    ii.append(dict(tenant=tenant,id="LINE-ORPHAN",activity_id="WORK-MISSING",period="2026-11",amount_cents=79000,currency="USD",invoice_ref="INV-11-999"))
    conn.execute(insert(activities),aa); conn.execute(insert(invoices),ii)
