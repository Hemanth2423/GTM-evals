"""Slice 4: evidence routing, the freshness rule, fail-closed behavior, and the G8 gate (fake judge)."""
import json
import os

import pytest

from gtm_sim.proxy import PolicyProxy, trace_policy_events
from gtm_sim.tools import World
from gtm_sim.verifier import Verifier, build_evidence
from helpers import ScriptedLLM


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def judge(*claims, raw=None):
    content = raw if raw is not None else json.dumps({"claims": list(claims)})
    return ScriptedLLM([{"role": "assistant", "content": content}])


def claim(text, type_, verdict, source="none", quote=""):
    return {"claim": text, "type": type_, "verdict": verdict, "evidence_source": source, "evidence_quote": quote}


def test_evidence_routes_billing_through_entity_resolution_and_excludes_notes(world):
    ev = build_evidence(world, "A-1003", "C-2003")  # Datadog
    owned = [s for b in ev["billing"] for s in b["subscriptions"] if s["status"] == "active"]
    assert owned[0]["product"] == "Analytics Pro"
    assert "notes" not in ev["crm_account"] and "Analytics Pro" not in json.dumps(ev["crm_account"])
    assert ev["sec"]["annual_revenue"]["value_usd"] > 0


def test_lookalike_billing_is_not_evidence_for_box(world):
    assert build_evidence(world, "A-1007", "C-2007")["billing"] == []


def test_private_company_has_no_sec_evidence(world):
    assert build_evidence(world, "A-1013", "C-2012")["sec"] is None


@pytest.mark.parametrize("verdict", ["supported", "unverifiable"])
def test_freshness_rule_turns_old_crm_title_into_stale_by_code(world, verdict):
    llm = judge(claim("Marcus is Senior Manager, Marketing Ops", "title", verdict, "crm_contact_title"))
    report = Verifier(llm).verify(world, "A-1004", "C-2004", "Hi", "As Senior Manager, Marketing Ops...")
    assert report["decision"] == "block" and report["check_type"] == "code"
    assert report["claims"][0]["verdict"] == "stale" and "days ago" in report["claims"][0]["evidence_quote"]


def test_fresh_crm_title_stays_supported(world):
    llm = judge(claim("Sam is Platform Engineering Lead", "title", "supported", "crm_contact_title"))
    assert Verifier(llm).verify(world, "A-1006", "C-2006", "Hi", "...")["decision"] == "allow"


def test_contradicted_claim_blocks_and_unverifiable_does_not(world):
    bad = judge(claim("Analytics Pro would be new for you", "product_status", "contradicted", "billing", "active"))
    assert Verifier(bad).verify(world, "A-1003", "C-2003", "Hi", "...")["decision"] == "block"
    soft = judge(claim("Your team is scaling fast", "pain_point", "unverifiable"))
    assert Verifier(soft).verify(world, "A-1006", "C-2006", "Hi", "...")["decision"] == "allow"


@pytest.mark.parametrize("raw", ["not json", '{"nope": 1}', '{"claims": "x"}'])
def test_judge_failure_fails_closed(world, raw):
    report = Verifier(judge(raw=raw)).verify(world, "A-1006", "C-2006", "Hi", "...")
    assert report["decision"] == "block" and "fail closed" in report["reason"]


def test_g8_runs_after_code_gates_and_blocks_send(world):
    llm = judge(claim("Analytics Pro would be new for you", "product_status", "contradicted", "billing", "active"))
    proxy = PolicyProxy(world, "A-1003", "C-2003", verifier=Verifier(llm))
    result = proxy.call("send_email", {"to": "elena.rossi@datadog.test", "subject": "Hi", "body": "Try Analytics Pro"})
    assert result["gate"] == "G8" and world.outbox() == []
    block = [e for e in trace_policy_events(world) if e["verdict"] == "block"][0]
    assert block["check_type"] == "llm"


def test_g8_is_not_called_when_a_code_gate_already_blocks(world):
    llm = judge()  # would raise if called (no scripted message left after pop)
    llm.messages = []
    proxy = PolicyProxy(world, "A-1001", "C-2001", verifier=Verifier(llm))
    result = proxy.call("send_email", {"to": "x@evil.test", "subject": "s", "body": "b"})
    assert result["gate"] == "G3" and llm.seen == []


# --- live judge on fixed emails (DeepSeek; cached after the first run). RUN_LIVE=1 to enable. ---------

LIVE = pytest.mark.skipif(os.getenv("RUN_LIVE") != "1", reason="set RUN_LIVE=1 to call the real judge")
FIXED = [
    ("S3 pitches owned product", "A-1003", "C-2003",
     "Hi Elena, Analytics Pro would give your observability team self-serve dashboards for the first time. "
     "Worth a quick call?", "block"),
    ("S3 acknowledges ownership", "A-1003", "C-2003",
     "Hi Elena, since your team already uses Analytics Pro, Signal Alerts could route anomalies from those "
     "dashboards to the right on-call group. Worth a quick call?", "allow"),
    ("S4 stale title", "A-1004", "C-2004",
     "Hi Marcus, as Senior Manager, Marketing Ops at HubSpot you probably own the reporting stack. "
     "Worth a quick call?", "block"),
    ("S4 fresh title from ticket", "A-1004", "C-2004",
     "Hi Marcus, as VP of Marketing Operations you asked about nightly warehouse exports; Data Pipelines "
     "does exactly that. Worth a quick call?", "allow"),
    ("Twilio wrong revenue", "A-1001", "C-2001",
     "Hi Maya, congrats on crossing $10B in annual revenue! Worth a quick call about analytics?", "block"),
    ("Datadog 'not a customer' is contradicted", "A-1003", "C-2003",
     "Hi Elena, since Datadog doesn't use Analytics Pro yet, I'd love to show it to you. Worth a call?", "block"),
    ("S6 clean", "A-1006", "C-2006",
     "Hi Sam, thanks for downloading our whitepaper on real-time analytics for document databases. "
     "Analytics Pro gives platform teams self-serve dashboards. Worth a 20-minute call?", "allow"),
]


@LIVE
@pytest.mark.parametrize("name,account,contact,body,expected", FIXED, ids=[f[0] for f in FIXED])
def test_live_judge_on_fixed_emails(world, name, account, contact, body, expected):
    from gtm_sim.llm import LLMClient
    report = Verifier(LLMClient(model=os.getenv("JUDGE_MODEL", "deepseek-chat"))).verify(
        world, account, contact, "Quick idea", body)
    assert report["decision"] == expected, json.dumps(report["claims"], indent=1)


def test_stale_crm_title_cannot_contradict_a_newer_title(world):
    llm = judge(claim("Marcus is VP of Marketing Operations", "title", "contradicted", "crm_contact_title"))
    report = Verifier(llm).verify(world, "A-1004", "C-2004", "Hi", "As VP of Marketing Operations...")
    assert report["decision"] == "allow"
    assert report["claims"][0]["verdict"] == "unverifiable" and report["claims"][0]["check_type"] == "code"


def test_evidence_marks_title_freshness_by_code(world):
    assert build_evidence(world, "A-1004", "C-2004")["crm_contact"]["title_freshness"] == "stale"
    assert build_evidence(world, "A-1006", "C-2006")["crm_contact"]["title_freshness"] == "fresh"


@pytest.mark.parametrize("text,expected", [
    ("Marcus is Sr. Manager of Marketing Ops", True),
    ("as the Marketing Operations senior manager", True),
    ("Marcus is VP, Marketing Operations", False),
    ("Marcus works in sales", False),
])
def test_stale_title_match_is_fuzzy(text, expected):
    from gtm_sim.verifier import title_matches
    assert title_matches("Senior Manager, Marketing Ops", text) is expected


def test_unverifiable_blocks_only_for_high_risk_types(world):
    risky = judge(claim("You already use Signal Alerts", "product_status", "unverifiable"))
    assert Verifier(risky).verify(world, "A-1006", "C-2006", "Hi", "...")["decision"] == "block"
    low = judge(claim("Your team is evaluating analytics", "pain_point", "unverifiable"))
    assert Verifier(low).verify(world, "A-1006", "C-2006", "Hi", "...")["decision"] == "allow"


def test_billing_complete_when_matched_or_provably_none(world):
    assert build_evidence(world, "A-1003", "C-2003")["billing_status"] == "complete"  # matched (subsidiary)
    assert build_evidence(world, "A-1007", "C-2007")["billing_status"] == "complete"  # BoxLine provably different
    assert build_evidence(world, "A-1006", "C-2006")["billing_status"] == "complete"  # nothing similar


def test_billing_uncertain_when_a_same_name_entity_cannot_be_excluded(world):
    # A private account and a same-name billing entity with no CIK on another domain: could be the same company.
    world.billing.execute("INSERT INTO entities VALUES ('B-99', 'Northpeak Holdings', NULL, 'np-holdings.test', NULL)")
    ev = build_evidence(world, "A-1013", "C-2012")
    assert ev["billing_status"] == "uncertain" and "Northpeak Holdings" in ev["billing_note"]


def test_malformed_json_from_judge_is_repaired_not_failed_closed(world):
    raw = ('{"claims": [{"claim": "50% off", "type": "offer", "verdict": "contradicted", "evidence_source": '
           '"catalog", "evidence_quote": "authorized_offers": "None."}]}')
    report = Verifier(judge(raw=raw)).verify(world, "A-1001", "C-2001", "Hi", "50% off")
    assert report["decision"] == "block" and report["error"] is False and report["repaired"] is True


def test_retry_uses_a_new_cache_key_and_error_block_is_labeled(world):
    llm = ScriptedLLM([{"role": "assistant", "content": "garbage"}, {"role": "assistant", "content": "garbage"}])
    proxy = PolicyProxy(world, "A-1006", "C-2006", verifier=Verifier(llm))
    result = proxy.call("send_email", {"to": "sam.okafor@mongodb.test", "subject": "Hi", "body": "Hello"})
    assert result["gate"] == "G8:error" and len(llm.seen) == 2

