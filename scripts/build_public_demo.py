"""Build a static, synthetic-only fixture using the canonical Python engine.

No database, account information, secrets, external provider, or client data are read.
The hosted demo replays these fixed outputs; it does not run Python in the browser.
"""
import csv
import json
from pathlib import Path
from scopeledger.engine import reconcile
from scopeledger.intelligence import model_bundle, score_case, collect, retrieve, recommend

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend/src/public-demo-fixture.json"


def read(name, ints, nullable=()):
    with (ROOT / f"data/{name}-synthetic.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        for key in ints:
            row[key] = int(row[key])
        for key in nullable:
            row[key] = row[key] or None
    return rows


def main():
    contracts = read("contracts", ["rate_cents", "version"], ["effective_to"])
    activities = read("activities", ["minutes", "approved"], ["po_ref"])
    invoices = read("invoices", ["amount_cents"])
    periods = sorted({r["date"][:7] for r in activities} | {r["period"] for r in invoices})
    snapshot, investigations = {}, {}
    for period in periods:
        fingerprint, summary, cases = reconcile(contracts, activities, invoices, period)
        for finding in cases:
            finding.update(id=f'{period}-{finding["activity_id"]}', revision=1, status="open", assignee=None,
                           risk_score=score_case(finding), period=period)
            state = {"case": finding, "contracts": [r for r in contracts if r["client"] == finding["client"]]}
            # Same deterministic node functions as the production LangGraph graph.
            investigations[finding["id"]] = collect(state) | retrieve(state) | recommend(state) | {
                "method": "Precomputed Python evidence and TF-IDF investigation (browser replay)",
                "note": "No live backend, LLM or autonomous action."
            }
        snapshot[period] = {"run": {"id": fingerprint[:16], "fingerprint": fingerprint, "created_at": f"{period}-28T12:00:00Z"},
                            "summary": summary, "cases": sorted(cases, key=lambda r: (-r["risk_score"], r["id"]))}
    assert snapshot["2026-11"]["summary"]["exception_count"] == 15
    assert snapshot["2026-11"]["summary"]["potential_leakage_cents"] == 302284
    OUT.write_text(json.dumps({"periods": periods, "snapshots": snapshot, "investigations": investigations,
                               "datasets": {"contracts": contracts, "activities": activities, "invoices": invoices},
                               "model": model_bundle()[1]}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print("Generated", OUT, "from", len(activities), "synthetic work records.")

if __name__ == "__main__":
    main()
