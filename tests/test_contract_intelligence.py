import pytest
from scopeledger.contract_intelligence import EXAMPLE, ExtractionRequest, extract_contract, Candidate, EvidenceField, local_candidate, ExtractionError, provider_available, openai_candidate

def test_local_example_verified():
    r=extract_contract(ExtractionRequest(document=EXAMPLE))
    assert r["required_fields_complete"] and r["verified_fields"]==6
    assert r["fields"]["hourly_rate_usd"]["value"]==12500
    assert r["fields"]["effective_from"]["quote"] in EXAMPLE
    assert r["review_required"]

def test_duplicate_or_bad_rate_not_guessed():
    r=extract_contract(ExtractionRequest(document=EXAMPLE+"\nHourly rate (USD): 150.00"))
    assert not r["required_fields_complete"] and not r["fields"]["hourly_rate_usd"]["verified"]
    r=extract_contract(ExtractionRequest(document=EXAMPLE.replace("125.00","-125.00")))
    assert not r["required_fields_complete"]

def test_date_conflict_fails_closed():
    r=extract_contract(ExtractionRequest(document=EXAMPLE.replace("2026-12-31","2026-01-01")))
    assert r["end_date_review_required"] and not r["fields"]["effective_to"]["verified"]

def test_external_quotes_validated(monkeypatch):
    c=local_candidate(EXAMPLE)
    c.client=EvidenceField(value="Invented Ltd",quote="Client: Fake Ltd")
    c.hourly_rate_usd=EvidenceField(value="12",quote="Hourly rate (USD): 125.00")
    monkeypatch.setattr("scopeledger.contract_intelligence.openai_candidate",lambda _:c)
    r=extract_contract(ExtractionRequest(document=EXAMPLE,provider="openai",external_consent=True))
    assert not r["fields"]["client"]["verified"]
    assert not r["fields"]["hourly_rate_usd"]["verified"]
    assert not r["required_fields_complete"]

def test_provider_disabled_by_default(monkeypatch):
    monkeypatch.delenv("ALLOW_EXTERNAL_CONTRACT_AI",raising=False)
    assert not provider_available()
    with pytest.raises(ExtractionError):openai_candidate(EXAMPLE)

def test_provider_contract_mock(monkeypatch):
    monkeypatch.setenv("ALLOW_EXTERNAL_CONTRACT_AI","true")
    monkeypatch.setenv("OPENAI_API_KEY","mock-test-key")
    monkeypatch.setenv("OPENAI_MODEL","mock-test-model")
    class Response:
        def raise_for_status(self):pass
        def json(self):
            return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":local_candidate(EXAMPLE).model_dump_json()}]}]}
    def fake_post(url,**kwargs):
        assert url.endswith("/v1/responses")
        assert kwargs["json"]["store"] is False and kwargs["json"]["text"]["format"]["strict"] is True
        assert kwargs["json"]["input"]==EXAMPLE
        return Response()
    monkeypatch.setattr("scopeledger.contract_intelligence.httpx.post",fake_post)
    r=extract_contract(ExtractionRequest(document=EXAMPLE,provider="openai",external_consent=True))
    assert r["verified_fields"]==6

def test_formula_leading_extracted_text_rejected():
    r=extract_contract(ExtractionRequest(document=EXAMPLE.replace("Example Consulting","=HYPERLINK(\"example\")")))
    assert not r["fields"]["client"]["verified"]
