"""Reproducible synthetic model and reconciliation benchmark."""
import json, time, platform
from scopeledger.intelligence import model_bundle
from scopeledger.engine import reconcile

def main():
    c={"id":"SOW-1@1","client":"Synthetic","project":"Synthetic","service":"Development","description":"Development","rate_cents":10000,"effective_from":"2026-01-01","effective_to":None,"currency":"USD","version":1}
    report={"python":platform.python_version(),"model":model_bundle()[1],"reconciliation":[]}
    for n in (1000,10000,50000):
        activities=[{"id":f"A{i}","contract_id":"SOW-1","service":"Development","description":"Development completed","date":"2026-11-01","minutes":60,"approved":1,"po_ref":"PO-1"} for i in range(n)]
        invoices=[{"id":f"I{i}","activity_id":f"A{i}","period":"2026-11","amount_cents":10000 if i%10 else 8000,"currency":"USD","invoice_ref":f"INV{i}"} for i in range(n)]
        times=[]
        for _ in range(3):
            start=time.perf_counter();fp,summary,findings=reconcile([c],activities,invoices,"2026-11");times.append(time.perf_counter()-start)
        assert summary["exception_count"]==n//10 and summary["potential_leakage_cents"]==n//10*2000
        report["reconciliation"].append({"records":n,"flagged":len(findings),"seconds_min":round(min(times),4),"seconds_median":round(sorted(times)[1],4),"potential_leakage_cents":summary["potential_leakage_cents"]})
    report["limitations"]="In-memory algorithm timing, synthetic records, excludes database, ingestion, concurrency, ML scoring, network and frontend. Not a production throughput SLA."
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
