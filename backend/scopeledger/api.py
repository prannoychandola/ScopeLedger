import os, secrets, uuid, csv, io, logging, re, tempfile
from collections import Counter
from datetime import date
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, Header, Query, Request
from fastapi.responses import StreamingResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select, insert, update
from sqlalchemy.exc import IntegrityError
from prometheus_client import Counter as MetricCounter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from .db import make_engine, users, contracts, activities, invoices, runs, cases, audit, rows, write_scope
from .migrate import upgrade_database
from .deployment import enforce_mode
from .limits import WindowLimiter
from .contract_intelligence import ExtractionRequest, extract_contract, provider_available, ExtractionError
from .security import issue, subject, verify_password, password_hash
from .seed import now, seed_data, seed_users, DEMO_TENANT
from .engine import reconcile
from .intelligence import score_case, model_bundle, investigate
from .public_demo import cookie_tenant, sandbox_login, PERIODS

log=logging.getLogger("scopeledger")
REQUESTS=MetricCounter("scopeledger_http_requests_total","HTTP requests",["method","status"])
LATENCY=Histogram("scopeledger_http_request_seconds","HTTP request latency",["method"])
PERIOD=r"^\d{4}-(0[1-9]|1[0-2])$"
ID=r"^[A-Za-z0-9][A-Za-z0-9_.@-]{0,79}$"
KINDS=["unbilled_work","underbilling","overbilling","duplicate_invoice","scope_review","approval_missing","purchase_order_missing","contract_gap","orphan_invoice","currency_mismatch"]
def uid(): return uuid.uuid4().hex
def record(conn,tenant,actor,action,target,details):
    conn.execute(insert(audit).values(tenant=tenant,id=uid(),timestamp=now(),actor=actor,action=action,target=target,details=details))
def scoped(conn,table,tenant,id):
    row=conn.execute(select(table).where(table.c.tenant==tenant,table.c.id==id)).mappings().first()
    if not row: raise HTTPException(404,"Record not found")
    return dict(row)
def latest(conn,tenant,period):
    return conn.execute(select(runs).where(runs.c.tenant==tenant,runs.c.period==period).order_by(runs.c.created_at.desc()).limit(1)).mappings().first()
def case_rows(conn,tenant,run):
    if not run:return []
    return [dict(x) for x in conn.execute(select(cases).where(cases.c.tenant==tenant,cases.c.run_id==run["id"]).order_by(cases.c.risk_score.desc(),cases.c.id)).mappings()]
def run_reconciliation(conn,tenant,period,actor):
    fp,summary,findings=reconcile(rows(conn,contracts,tenant),rows(conn,activities,tenant),rows(conn,invoices,tenant),period)
    existing=conn.execute(select(runs).where(runs.c.tenant==tenant,runs.c.period==period,runs.c.fingerprint==fp)).mappings().first()
    if existing:return {**dict(existing),"reused":True}
    previous=latest(conn,tenant,period)
    previous_cases={x["activity_id"]:x for x in case_rows(conn,tenant,previous)}
    rid=uid(); timestamp=now()
    result=dict(tenant=tenant,id=rid,period=period,fingerprint=fp,created_at=timestamp,created_by=actor,summary=summary)
    conn.execute(insert(runs).values(**result))
    carried=0
    for f in findings:
        predecessor=previous_cases.get(f["activity_id"])
        unchanged=bool(predecessor and all(predecessor[k]==v for k,v in f.items()))
        carry=unchanged and predecessor["status"]!="open"
        case_id=uid()
        conn.execute(insert(cases).values(tenant=tenant,id=case_id,run_id=rid,period=period,**f,
            risk_score=score_case(f),status=predecessor["status"] if carry else "open",revision=1,
            assignee=predecessor["assignee"] if carry else None,created_at=timestamp,updated_at=timestamp))
        if carry:
            carried+=1
            record(conn,tenant,actor,"case.carried_forward",case_id,{
                "previous_case_id":predecessor["id"],"previous_run_id":predecessor["run_id"],
                "previous_revision":predecessor["revision"],"status":predecessor["status"],
                "comment":"Review retained because all financial inputs and evidence for this case are unchanged."})
    record(conn,tenant,actor,"reconciliation.completed",rid,{"period":period,"exceptions":len(findings),"fingerprint":fp,"carried_reviews":carried})
    return {**result,"reused":False,"carried_reviews":carried}

class Login(BaseModel):
    email:str=Field(max_length=200)
    password:str=Field(min_length=1,max_length=256)
class NewUser(BaseModel):
    email:str=Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",max_length=200)
    name:str=Field(min_length=1,max_length=100)
    role:Literal["analyst","reviewer"]
    password:str=Field(min_length=12,max_length=128)
    @field_validator("email",mode="before")
    @classmethod
    def normalize_email(cls,value):
        return value.casefold() if isinstance(value,str) else value
class RunRequest(BaseModel):
    period:str=Field(pattern=PERIOD)
class Transition(BaseModel):
    status:Literal["in_review","confirmed","dismissed","resolved"]
    revision:int=Field(ge=1)
    comment:str=Field(min_length=3,max_length=1500)
    resolution_reference:str|None=Field(None,max_length=120)
class ImportRequest(BaseModel):
    dataset:Literal["contracts","activities","invoices"]
    csv_text:str=Field(min_length=5,max_length=2_000_000)

class ContractRow(BaseModel):
    id:str=Field(pattern=ID); client:str=Field(min_length=1,max_length=120)
    project:str=Field(min_length=1,max_length=120); service:str=Field(min_length=1,max_length=100)
    description:str=Field(min_length=1,max_length=2000)
    rate_cents:int=Field(gt=0,le=10_000_000)
    effective_from:date; effective_to:date|None=None
    currency:Literal["USD"]="USD"; version:int=Field(ge=1,le=9999)
    @model_validator(mode="after")
    def valid(self):
        if not self.id.endswith("@"+str(self.version)) or self.id.count("@")!=1:raise ValueError("id must be BASE@version")
        if self.effective_to and self.effective_to<self.effective_from:raise ValueError("end before start")
        return self
class ActivityRow(BaseModel):
    id:str=Field(pattern=ID); contract_id:str=Field(pattern=ID)
    service:str=Field(min_length=1,max_length=100); description:str=Field(min_length=1,max_length=2000)
    date:date; minutes:int=Field(gt=0,le=100_000)
    approved:int=Field(ge=0,le=1); po_ref:str|None=Field(None,max_length=100)
    @field_validator("contract_id")
    @classmethod
    def base_id(cls,v):
        if "@" in v:raise ValueError("Use base contract ID without version")
        return v
class InvoiceRow(BaseModel):
    id:str=Field(pattern=ID); activity_id:str=Field(pattern=ID)
    period:str=Field(pattern=PERIOD); amount_cents:int=Field(ge=0,le=1_000_000_000_000)
    currency:Literal["USD"]="USD"; invoice_ref:str=Field(min_length=1,max_length=100)
DATASETS={"contracts":(contracts,ContractRow),"activities":(activities,ActivityRow),"invoices":(invoices,InvoiceRow)}

def create_app(database_url=None,demo=None,secret=None,seed=True,public_sandbox=None):
    is_demo=(os.getenv("DEMO_MODE","true").lower()=="true") if demo is None else demo
    public_sandbox = (os.getenv("PUBLIC_SANDBOX","false").lower()=="true") if public_sandbox is None else public_sandbox
    public_dir = None
    if public_sandbox:
        if not is_demo:
            raise RuntimeError("Hosted public sandbox requires DEMO_MODE=true")
        # Never connect a public demo to a configured/private database.
        if database_url is not None:
            raise RuntimeError("Public sandbox always uses a fresh disposable SQLite database")
        public_dir = tempfile.TemporaryDirectory(prefix="scopeledger-public-")
        database_url = "sqlite:///" + public_dir.name + "/sandbox.db"
    secret=secret or os.getenv("SESSION_SECRET")
    if not secret:
        if not is_demo:raise RuntimeError("SESSION_SECRET required outside demo")
        secret=secrets.token_urlsafe(48)
    if not is_demo and len(secret)<32:raise RuntimeError("SESSION_SECRET must be at least 32 characters")
    engine=make_engine(database_url)
    throttle=WindowLimiter()
    dummy_password=password_hash(secrets.token_urlsafe(32))
    @asynccontextmanager
    async def lifespan(app):
        try:
            upgrade_database(engine)
            with write_scope(engine,"__bootstrap__") as c:
                enforce_mode(c,is_demo)
                if is_demo and not public_sandbox:
                    seed_users(c)
                    if seed:
                        seed_data(c)
                        for period in ["2026-09","2026-10","2026-11"]:run_reconciliation(c,DEMO_TENANT,period,"system@scopeledger.local")
                elif not is_demo:
                    email=os.getenv("ADMIN_EMAIL"); pw=os.getenv("ADMIN_PASSWORD")
                    if not c.execute(select(users.c.email)).first():
                        if not email or not pw or len(pw)<12 or len(email.casefold())>200 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or email.casefold().endswith("@scopeledger.local"):
                            raise RuntimeError("Configure a valid non-demo ADMIN_EMAIL and ADMIN_PASSWORD (12+ chars)")
                        seed_users(c,False,email.casefold(),pw)
            yield
        finally:
            engine.dispose()
            if public_dir: public_dir.cleanup()
    app=FastAPI(title="ScopeLedger API",version="2.0.0",lifespan=lifespan)
    app.state.engine=engine
    @app.middleware("http")
    async def metrics(request:Request,call_next):
        if public_sandbox and request.url.path.startswith("/api/") and request.method != "GET":
            try:
                if request.headers.get("transfer-encoding") or int(request.headers.get("content-length","0")) > 65536:
                    return JSONResponse({"detail":"Public sandbox request too large"}, status_code=413)
                ip=request.client.host if request.client else "unknown"
                throttle.check(("public-write",ip),120)
            except (ValueError,HTTPException) as exc:
                return JSONResponse({"detail":"Public sandbox request limit reached"},status_code=429)
            if request.url.path in ("/api/import","/api/users"):
                return JSONResponse({"detail":"Imports and account provisioning are disabled in the hosted sandbox"}, status_code=403)
        with LATENCY.labels(request.method).time():
            response=await call_next(request)
        REQUESTS.labels(request.method,str(response.status_code)).inc()
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        if request.url.path.startswith("/api"): response.headers["Cache-Control"]="no-store"
        return response

    def user(request:Request,authorization:str|None=Header(None)):
        if not authorization or not authorization.startswith("Bearer "):raise HTTPException(401,"Authentication required")
        email=subject(authorization[7:],secret)
        with engine.connect() as c:
            result=c.execute(select(users).where(users.c.email==email)).mappings().first()
            if not result or (not is_demo and result["tenant"]==DEMO_TENANT):raise HTTPException(401,"Unknown user")
            if public_sandbox and cookie_tenant(request,secret)!=result["tenant"]:raise HTTPException(401,"Sandbox expired or belongs to another browser")
            return {k:v for k,v in dict(result).items() if k!="password_hash"}
    def require(u,roles):
        if u["role"] not in roles:raise HTTPException(403,"Your role cannot perform this action")

    @app.get("/api/health")
    def health():
        from sqlalchemy import text
        with engine.connect() as c:c.execute(text("SELECT 1"))
        return {"status":"ok","demo_mode":is_demo,"public_sandbox":public_sandbox,"currency":"USD","version":"2.0.0"}
    @app.get("/metrics")
    def metrics_export():return Response(generate_latest(),media_type=CONTENT_TYPE_LATEST)
    @app.post("/api/login")
    def login(data:Login,request:Request):
        ip=request.client.host if request.client else "unknown"
        throttle.check(("login_ip",ip),120)
        throttle.check(("login_user",ip,data.email.casefold()),20)
        if public_sandbox:return sandbox_login(engine,request,data,secret,throttle,run_reconciliation)
        with engine.connect() as c:
            row=c.execute(select(users).where(users.c.email==data.email.casefold())).mappings().first()
        verified=verify_password(data.password,row["password_hash"] if row else dummy_password)
        if not row or not verified or (not is_demo and row["tenant"]==DEMO_TENANT):raise HTTPException(401,"Invalid credentials")
        return {"token":issue(row["email"],secret),"user":{k:v for k,v in dict(row).items() if k!="password_hash"}}
    @app.get("/api/me")
    def me(u=Depends(user)):return u
    @app.get("/api/users")
    def team(u=Depends(user)):
        require(u,{"admin"})
        with engine.connect() as c:
            return [dict(x) for x in c.execute(select(users.c.email,users.c.name,users.c.role).where(users.c.tenant==u["tenant"])).mappings()]
    @app.post("/api/users")
    def add_user(data:NewUser,u=Depends(user)):
        require(u,{"admin"})
        email=data.email.casefold()
        try:
            with write_scope(engine,u["tenant"]) as c:
                c.execute(insert(users).values(email=email,tenant=u["tenant"],name=data.name,role=data.role,password_hash=password_hash(data.password)))
                record(c,u["tenant"],u["email"],"user.created",email,{"role":data.role})
        except IntegrityError:raise HTTPException(409,"Account could not be created; use a different email.")
        return {"email":email,"name":data.name,"role":data.role}
    @app.get("/api/periods")
    def periods(u=Depends(user)):
        with engine.connect() as c:
            p={a["date"][:7] for a in rows(c,activities,u["tenant"])}|{a["period"] for a in rows(c,invoices,u["tenant"])}
            return sorted(p,reverse=True)
    @app.post("/api/reconcile")
    def run(data:RunRequest,u=Depends(user)):
        require(u,{"analyst","admin"})
        if public_sandbox and data.period not in PERIODS:raise HTTPException(422,"Choose a synthetic billing period")
        try:
            with write_scope(engine,u["tenant"]) as c:return run_reconciliation(c,u["tenant"],data.period,u["email"])
        except IntegrityError:
            # Concurrent identical run: unique constraint ensures single commit.
            with engine.connect() as c:
                fp,_,_=reconcile(rows(c,contracts,u["tenant"]),rows(c,activities,u["tenant"]),rows(c,invoices,u["tenant"]),data.period)
                rr=c.execute(select(runs).where(runs.c.tenant==u["tenant"],runs.c.fingerprint==fp,runs.c.period==data.period)).mappings().first()
                if rr:return {**dict(rr),"reused":True}
            raise HTTPException(409,"Concurrent data change; retry reconciliation")
    @app.get("/api/dashboard")
    def dashboard(period:str=Query(pattern=PERIOD),u=Depends(user)):
        t=u["tenant"]
        with engine.connect() as c:
            rr=latest(c,t,period); findings=case_rows(c,t,rr)
            history=[]
            distinct=sorted({r["period"] for r in rows(c,runs,t)})
            for p in distinct[-12:]:
                r=latest(c,t,p);history.append({"period":p,**r["summary"]})
            if rr:
                summary=rr["summary"]; counts=dict(Counter(f["status"] for f in findings))
            else:summary={k:0 for k in ("activity_count","invoice_line_count","matched","exception_count","expected_cents","billed_cents","potential_leakage_cents","potential_overbilling_cents")}|{"by_kind":{}}; counts={}
            confirmed=sum(max(0,f["delta_cents"] or 0) for f in findings if f["status"] in ("confirmed","resolved") and f["kind"] in ("unbilled_work","underbilling"))
            resolved=sum(max(0,f["delta_cents"] or 0) for f in findings if f["status"]=="resolved" and f["kind"] in ("unbilled_work","underbilling"))
            return {"period":period,"run":dict(rr) if rr else None,"summary":summary,"status_counts":counts,
                "confirmed_cents":confirmed,"resolved_cents":resolved,"history":history,"cases":findings,"demo_mode":is_demo,"public_sandbox":public_sandbox}
    @app.get("/api/cases")
    def list_cases(period:str=Query(pattern=PERIOD),status:str|None=None,kind:str|None=None,u=Depends(user)):
        with engine.connect() as c:
            findings=case_rows(c,u["tenant"],latest(c,u["tenant"],period))
            return [f for f in findings if (not status or f["status"]==status) and (not kind or f["kind"]==kind)]
    @app.get("/api/cases/{id}")
    def detail(id:str,u=Depends(user)):
        with engine.connect() as c:
            f=scoped(c,cases,u["tenant"],id)
            trail=[dict(x) for x in c.execute(select(audit).where(audit.c.tenant==u["tenant"],audit.c.target==id).order_by(audit.c.timestamp)).mappings()]
            return {**f,"trail":trail}
    @app.post("/api/cases/{id}/investigate")
    def analysis(id:str,u=Depends(user)):
        with engine.connect() as c:
            f=scoped(c,cases,u["tenant"],id)
            # Limit suggestions to same commercial client, and never expose another tenant.
            related=[r for r in rows(c,contracts,u["tenant"]) if r["client"]==f["client"]]
            return investigate(f,related)
    @app.post("/api/cases/{id}/transition")
    def transition(id:str,data:Transition,u=Depends(user)):
        t=u["tenant"]
        allowed={"open":{"in_review"},"in_review":{"confirmed","dismissed"},"confirmed":{"resolved"},"dismissed":set(),"resolved":set()}
        with write_scope(engine,t) as c:
            f=scoped(c,cases,t,id)
            current_run=latest(c,t,f["period"])
            if not current_run or current_run["id"]!=f["run_id"]:
                raise HTTPException(409,"Case belongs to a superseded snapshot; reload the latest workbench")
            if f["revision"]!=data.revision:raise HTTPException(409,"Case changed; refresh before retry")
            if data.status not in allowed[f["status"]]:raise HTTPException(409,"Invalid status transition")
            if data.status=="in_review":
                require(u,{"analyst","admin"}); assignee=u["email"]
            else:
                require(u,{"reviewer","admin"})
                if u["email"]==f["assignee"]:raise HTTPException(403,"Independent approval required")
                assignee=f["assignee"]
            if data.status=="resolved" and not (data.resolution_reference or "").strip():raise HTTPException(422,"Resolution reference required")
            result=c.execute(update(cases).where(cases.c.tenant==t,cases.c.id==id,cases.c.revision==data.revision).values(
                status=data.status,assignee=assignee,revision=data.revision+1,updated_at=now()))
            if result.rowcount!=1:raise HTTPException(409,"Concurrent update")
            record(c,t,u["email"],"case."+data.status,id,{"from":f["status"],"to":data.status,"comment":data.comment,
                "resolution_reference":data.resolution_reference})
            return scoped(c,cases,t,id)
    @app.get("/api/contract-intelligence/config")
    def extraction_config(u=Depends(user)):
        return {"local_enabled":True,"external_enabled":not public_sandbox and provider_available(),"provider":"OpenAI Responses API"}
    @app.post("/api/contract-intelligence/extract")
    def extraction(data:ExtractionRequest,u=Depends(user)):
        require(u,{"admin","analyst"})
        throttle.check(("extract",u["tenant"],u["email"]),20)
        if data.provider=="openai":
            if public_sandbox or not provider_available():raise HTTPException(503,"External contract extraction is not configured")
            if not data.external_consent:raise HTTPException(422,"Confirm permission to send this document to the external provider")
        try:result=extract_contract(data)
        except ExtractionError as exc:raise HTTPException(502,str(exc))
        with write_scope(engine,u["tenant"]) as c:
            record(c,u["tenant"],u["email"],"contract.draft_extracted",result["document_sha256"],
                   {"provider":data.provider,"verified_fields":result["verified_fields"],"review_required":True})
        return result
    @app.get("/api/data/{dataset}")
    def dataset(dataset:Literal["contracts","activities","invoices"],u=Depends(user)):
        with engine.connect() as c:return rows(c,DATASETS[dataset][0],u["tenant"])
    @app.post("/api/import")
    def import_data(data:ImportRequest,u=Depends(user)):
        require(u,{"admin","analyst"}); t=u["tenant"]
        table,model=DATASETS[data.dataset]
        reader=csv.DictReader(io.StringIO(data.csv_text.lstrip("\ufeff")))
        required={name for name,field in model.model_fields.items() if field.is_required()}
        if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames) or not required.issubset(reader.fieldnames) or set(reader.fieldnames)-set(model.model_fields):
            raise HTTPException(422,"Invalid header; download a sample CSV for the required fields")
        records=[]; ids=set()
        try:
            for n,row in enumerate(reader,2):
                if n>5001:raise HTTPException(422,"Maximum 5000 records per import")
                if None in row:raise HTTPException(422,f"Row {n}: unexpected extra fields")
                parsed=model.model_validate({k:(None if v=="" and k in ("effective_to","po_ref") else v) for k,v in row.items()}).model_dump(mode="json")
                if parsed["id"] in ids:raise HTTPException(422,f"Row {n}: duplicate record ID")
                ids.add(parsed["id"]);records.append(parsed)
        except ValidationError as exc:raise HTTPException(422,f"CSV row {n}: {exc.errors()[0]['msg']}")
        if not records:raise HTTPException(422,"No records to import")
        added=0; skipped=0
        try:
            with write_scope(engine,t) as c:
                existing={r["id"]:r for r in rows(c,table,t)}
                for r in records:
                    if r["id"] in existing:
                        if all(existing[r["id"]].get(k)==v for k,v in r.items()):skipped+=1;continue
                        raise HTTPException(409,"Existing ID has different content: "+r["id"])
                    if table is contracts:
                        for old in existing.values():
                            if old["id"].split("@")[0]!=r["id"].split("@")[0]:continue
                            if r["effective_from"] <= (old["effective_to"] or "9999-12-31") and old["effective_from"] <= (r["effective_to"] or "9999-12-31"):
                                raise HTTPException(422,"Overlapping contract versions: "+r["id"])
                    c.execute(insert(table).values(tenant=t,**r)); existing[r["id"]]=r; added+=1
                record(c,t,u["email"],"data.imported",data.dataset,{"added":added,"skipped":skipped})
        except IntegrityError:raise HTTPException(409,"Concurrent import; retry safely")
        return {"dataset":data.dataset,"inserted":added,"unchanged":skipped}
    @app.get("/api/export")
    def export(period:str=Query(pattern=PERIOD),u=Depends(user)):
        with engine.connect() as c:
            findings=case_rows(c,u["tenant"],latest(c,u["tenant"],period))
        out=io.StringIO(); columns=["id","client","project","activity_id","kind","expected_cents","billed_cents","delta_cents","risk_score","status"]
        writer=csv.DictWriter(out,fieldnames=columns);writer.writeheader()
        def safe(v):return "'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
        for f in findings:writer.writerow({k:safe(f[k]) for k in columns})
        return Response(out.getvalue(),media_type="text/csv",headers={"Content-Disposition":f'attachment; filename="scopeledger-{period}.csv"'})
    @app.get("/api/audit")
    def audit_log(u=Depends(user)):
        with engine.connect() as c:return [dict(x) for x in c.execute(select(audit).where(audit.c.tenant==u["tenant"]).order_by(audit.c.timestamp.desc()).limit(200)).mappings()]
    @app.get("/api/model")
    def model_info(u=Depends(user)):return model_bundle()[1]
    static=os.getenv("STATIC_DIR","frontend/dist")
    if os.path.isdir(static):app.mount("/",StaticFiles(directory=static,html=True),name="frontend")
    return app
app=create_app()
