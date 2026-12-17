"""Pure, deterministic money and reconciliation rules. No ML affects amounts."""
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from collections import defaultdict, Counter

def cents(amount):
    return int((Decimal(str(amount))*100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

def expected_charge(rate_cents, minutes):
    return int((Decimal(rate_cents)*Decimal(minutes)/Decimal(60)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",",":"), default=str).encode()).hexdigest()

def canonical(items):
    return sorted(({k:v for k,v in x.items() if k!="tenant"} for x in items), key=lambda x:x["id"])

def reconcile(contracts, activities, invoices, period):
    contracts = canonical(contracts); activities = canonical(activities); invoices = canonical(invoices)
    relevant = [a for a in activities if a["date"].startswith(period)]
    bills = [i for i in invoices if i["period"] == period]
    grouped = defaultdict(list)
    for b in bills: grouped[b["activity_id"]].append(b)
    by_contract = defaultdict(list)
    for c in contracts: by_contract[c["id"].split("@")[0]].append(c)
    effective_contracts = {}
    results = []
    matched_count = 0
    total_expected = total_billed = 0
    known_ids = {a["id"] for a in relevant}
    def emit(kind, activity, contract, invoice_lines, expected, billed, reason):
        results.append({"kind":kind, "client":contract["client"] if contract else "Unmapped client",
            "project":contract["project"] if contract else "Unmapped project", "activity_id":activity["id"],
            "expected_cents":expected, "billed_cents":billed,
            "delta_cents":None if expected is None else expected-billed,
            "evidence":{"activity":activity,"contract":contract,"invoices":invoice_lines,"reason":reason}})
    for a in relevant:
        candidates = [c for c in by_contract[a["contract_id"]] if c["effective_from"] <= a["date"]
                      and (not c["effective_to"] or c["effective_to"] >= a["date"])]
        effective_contracts.update({c["id"]:c for c in candidates})
        contract = candidates[0] if len(candidates)==1 else None
        lines = grouped[a["id"]]
        billed = sum(i["amount_cents"] for i in lines)
        total_billed += billed
        if len(candidates) != 1:
            emit("contract_gap", a, None, lines, None, billed, "No unique effective contract version for service date.")
            results[-1]["evidence"]["contract_candidates"] = candidates
        elif any(i["currency"] != contract["currency"] for i in lines):
            emit("currency_mismatch", a, contract, lines, None, billed, "Invoice currency differs from contract; no conversion assumed.")
        elif a["service"].casefold() != contract["service"].casefold():
            emit("scope_review", a, contract, lines, None, billed, "Recorded service is not authorized by this rate card; review scope.")
        elif not a["approved"]:
            emit("approval_missing", a, contract, lines, None, billed, "Work has not been approved; no entitlement calculated.")
        elif not a["po_ref"]:
            emit("purchase_order_missing", a, contract, lines, None, billed, "Purchase order reference missing; review billing authorization.")
        else:
            expected = expected_charge(contract["rate_cents"], a["minutes"])
            total_expected += expected
            if len({i["invoice_ref"] for i in lines}) < len(lines):
                emit("duplicate_invoice", a, contract, lines, expected, billed, "Multiple lines share the same invoice reference for this activity.")
            elif expected > billed:
                emit("unbilled_work" if not lines else "underbilling", a, contract, lines, expected, billed,
                    "Approved contractual amount exceeds recorded invoice amount.")
            elif expected < billed:
                emit("overbilling", a, contract, lines, expected, billed, "Recorded invoice exceeds approved contractual amount.")
            else:
                matched_count += 1
    for activity_id, lines in sorted(grouped.items()):
        if activity_id not in known_ids:
            billed = sum(i["amount_cents"] for i in lines); total_billed += billed
            emit("orphan_invoice", {"id":activity_id,"description":"Missing activity in this billing period"}, None, lines, None, billed,
                "No matching work record in the selected period; check source completeness and timing.")
    positive = sum(max(0,c["delta_cents"] or 0) for c in results if c["kind"] in ("underbilling","unbilled_work"))
    over = sum(max(0,-(c["delta_cents"] or 0)) for c in results if c["kind"] in ("overbilling","duplicate_invoice"))
    # Unknown entitlement excluded from expected amount. All monetary inputs must be USD in v1.
    summary = {"activity_count":len(relevant),"invoice_line_count":len(bills),"matched":matched_count,
        "exception_count":len(results),"expected_cents":total_expected,"billed_cents":total_billed,
        "potential_leakage_cents":positive,"potential_overbilling_cents":over,
        "by_kind":dict(Counter(c["kind"] for c in results))}
    fp = digest({"contracts":canonical(effective_contracts.values()),"activities":relevant,"invoices":bills,"period":period,"rules_version":"1.1"})
    return fp, summary, results
