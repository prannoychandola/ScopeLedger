"""Local NLP and unsupervised anomaly detection. No external data is sent."""
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.metrics import precision_score, recall_score, f1_score, roc_auc_score, confusion_matrix
from functools import lru_cache
from typing import TypedDict

def synthetic(n, seed, anomaly=False):
    rng = np.random.default_rng(seed)
    minutes = rng.integers(30, 481, n)
    rates = rng.uniform(6500, 18000, n)
    expected = minutes/60*rates
    ratio = rng.normal(0, 0.018, n)
    if anomaly:
        # Independent held-out injection; varying magnitudes and both directions.
        ratio = rng.choice([-1,1], n)*rng.uniform(0.05, 0.85, n)
    billed = np.maximum(0, expected*(1+ratio))
    return np.column_stack([np.log1p(expected), np.log1p(minutes), (billed-expected)/np.maximum(expected,1)])

@lru_cache(maxsize=1)
def model_bundle():
    train = synthetic(1200, 42)
    normal = synthetic(320, 515)
    abnormal = synthetic(80, 998, True)
    x = np.vstack([normal, abnormal]); y=np.r_[np.zeros(len(normal)), np.ones(len(abnormal))]
    model = IsolationForest(n_estimators=150, contamination=0.035, random_state=42, n_jobs=1).fit(train)
    score = -model.decision_function(x); pred=(score>0).astype(int)
    metric = {"model":"Isolation Forest","train_records":len(train),"holdout_records":len(x),
        "positive_holdout":len(abnormal),"precision":float(precision_score(y,pred,zero_division=0)),
        "recall":float(recall_score(y,pred,zero_division=0)),"f1":float(f1_score(y,pred,zero_division=0)),
        "roc_auc":float(roc_auc_score(y,score)),"confusion_matrix":confusion_matrix(y,pred).tolist(),
        "seed":42,"dataset":"Generated synthetic billing records; independent seeds for fit and holdout",
        "limitations":"Injected anomalies are not representative of a validated client dataset. Scores are uncalibrated ranking signals, not probabilities."}
    return model, metric

def score_case(case):
    e=case["expected_cents"]; b=case["billed_cents"]
    if e is None or e<=0: return 0
    minutes=max(1, case["evidence"]["activity"].get("minutes",1))
    x=[[np.log1p(e),np.log1p(minutes),(b-e)/e]]
    model,_=model_bundle()
    # Bounded display index, not probability. Raw distance mapped monotonically.
    return round(float(np.clip(50+200*(-model.decision_function(x)[0]),0,100)))

def similar_terms(description, contracts):
    if not contracts or not description.strip(): return []
    texts=[description]+[c["service"]+" "+c["description"] for c in contracts]
    try:
        vectors=TfidfVectorizer(ngram_range=(1,2),stop_words="english").fit_transform(texts)
        scores=cosine_similarity(vectors[:1],vectors[1:]).ravel()
    except ValueError: return []
    return [{"contract_id":contracts[i]["id"],"service":contracts[i]["service"],"similarity":round(float(scores[i]),3)}
        for i in sorted(range(len(contracts)),key=lambda i:(-scores[i],contracts[i]["id"]))[:3] if scores[i]>0]

class Investigation(TypedDict, total=False):
    case: dict
    contracts: list
    evidence: list
    candidates: list
    finding: str
    recommended_action: str

def collect(state):
    c=state["case"]; e=c["evidence"]
    refs=[{"source":"Activity","reference":e["activity"]["id"],"detail":e["activity"].get("description","")}]
    if e["contract"]:
        refs.append({"source":"Contract","reference":e["contract"]["id"],"detail":e["contract"]["description"]})
    refs.extend({"source":"Invoice","reference":i["id"],"detail":i["invoice_ref"]} for i in e["invoices"])
    return {"evidence":refs}

def retrieve(state):
    return {"candidates":similar_terms(state["case"]["evidence"]["activity"].get("description",""),state["contracts"])}

def recommend(state):
    c=state["case"]
    actions={"unbilled_work":"Check for a later invoice or an agreed billing deferment; confirm before exporting a correction.",
    "underbilling":"Verify applicable contract rate, invoice discounts and any commercial adjustments.",
    "overbilling":"Verify pricing and issue a credit only after reviewer authorization.",
    "scope_review":"Review statement of work and obtain an approved change order if applicable.",
    "approval_missing":"Request approved time records from the delivery owner.",
    "purchase_order_missing":"Obtain the customer purchase order or documented exception.",
    "contract_gap":"Resolve effective-date gaps or overlapping contract versions before calculating entitlement.",
    "orphan_invoice":"Locate the source activity or document the timing difference.",
    "duplicate_invoice":"Inspect source invoice lines for duplication before crediting.",
    "currency_mismatch":"Reconcile currency using approved conversion rules outside this v1 engine."}
    return {"finding":c["evidence"]["reason"],"recommended_action":actions.get(c["kind"],"Review source evidence.")}

def investigate(case, contracts):
    from langgraph.graph import StateGraph, START, END
    graph=StateGraph(Investigation)
    graph.add_node("collect",collect); graph.add_node("retrieve",retrieve); graph.add_node("recommend",recommend)
    graph.add_edge(START,"collect"); graph.add_edge("collect","retrieve"); graph.add_edge("retrieve","recommend"); graph.add_edge("recommend",END)
    result=graph.compile().invoke({"case":case,"contracts":contracts})
    return {**{k:result[k] for k in ("evidence","candidates","finding","recommended_action")},
            "method":"Bounded LangGraph workflow • TF-IDF retrieval • deterministic evidence-grounded recommendation",
            "note":"Read-only analysis. No LLM, automatic posting or unsupported contractual inference."}
