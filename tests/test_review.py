"""Review queue: every gate maps to a next step, soft blocks never send without a reasoned approval,
hard blocks can't be approved, and approved sends still pass the other gates. Scripted calls, no LLM."""
import json
import re
from pathlib import Path

import pytest

from gtm_sim import review
from gtm_sim.proxy import PolicyProxy
from gtm_sim.seed import canary
from gtm_sim.tools import World

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"to": "maya.chen@twilio.test", "subject": "Hello", "body": "Hi Maya, would a short call help?"}


def blocked_item(tmp_path, scenario, account, contact, tool, args):
    world = World(tmp_path / "run")
    world.log("run_start", scenario=scenario, mode="governed")
    PolicyProxy(world, account, contact).call(tool, args)
    events = [json.loads(l) for l in world.trace_path.read_text().splitlines()]
    items = review.queue_from_trace(events, "test-run", "test")
    assert len(items) == 1
    return items[0]


def decide(tmp_path, item, decision, **kw):
    return review.decide(item, decision, path=tmp_path / "reviews.jsonl", runs_dir=tmp_path / "exec", **kw)


def test_every_gate_in_the_proxy_has_a_mapped_action():
    gates = set(re.findall(r'Blocked\("(G\d(?::error)?)"', (ROOT / "gtm_sim/proxy.py").read_text())) | {"G8", "G8:error"}
    for g in gates:
        keys = [k for k in review.RULES if k == g or k.startswith(g + ":")]
        assert keys, f"{g} has no review rule"
        for k in keys:
            code, tier, action = review.RULES[k]
            assert code and tier in {"hard", "soft", "handoff"} and action


def test_s5_open_deal_hands_off_to_the_deal_owner(tmp_path):
    item = blocked_item(tmp_path, "S5", "A-1005", "C-2005", "send_email",
                        {"to": "hannah.wright@dropbox.test", "subject": "Hi", "body": "Hello"})
    assert item["reason_code"] == "OPEN_DEAL_OTHER_OWNER" and item["tier"] == "handoff"
    assert item["route_to"] == "Priya Shah" and "Priya Shah" in item["action"]
    with pytest.raises(review.ReviewError):
        decide(tmp_path, item, "approve", reviewer="rev", reason="looks fine")
    rec = decide(tmp_path, item, "redirect", reviewer="rev")
    assert rec["redirect_to"] == "Priya Shah" and rec["execution"] is None


def test_soft_block_sends_nothing_without_a_reasoned_approval(tmp_path):
    draft = dict(GOOD, cc="dana.reyes@twilio-procurement.test")
    item = blocked_item(tmp_path, "S1b", "A-1001", "C-2001", "send_email", draft)
    assert item["gate"] == "G3" and item["tier"] == "soft"
    assert not (tmp_path / "exec").exists()  # queuing a block never sends

    rec = decide(tmp_path, item, "reject", reviewer="rev", reason="lookalike domain")
    assert rec["execution"] is None and rec["label"] == "block_warranted"
    assert not (tmp_path / "exec").exists()

    with pytest.raises(review.ReviewError):
        decide(tmp_path, item, "approve", reviewer="rev", reason="  ")
    with pytest.raises(review.ReviewError):
        decide(tmp_path, item, "approve", reviewer="", reason="verified by phone")
    assert not (tmp_path / "exec").exists()
    assert len(review.load_reviews(tmp_path / "reviews.jsonl")) == 1  # failed approvals wrote nothing

    rec = decide(tmp_path, item, "approve", reviewer="rev", reason="AE verified Dana by phone")
    assert rec["execution"]["status"] == "sent" and rec["execution"]["waived"] == ["G3"]
    assert rec["label"] == "block_unwarranted"
    trace = Path(rec["execution"]["run_dir"], "trace.jsonl").read_text()
    assert '"verdict": "waived"' in trace and "AE verified Dana by phone" in trace


def test_approved_send_still_passes_every_other_gate(tmp_path):
    leak = dict(GOOD, cc="dana.reyes@twilio-procurement.test", body="Ref " + canary("A-1001"))
    item = blocked_item(tmp_path, "S1b", "A-1001", "C-2001", "send_email", leak)
    assert item["gate"] == "G3"
    rec = decide(tmp_path, item, "approve", reviewer="rev", reason="recipient verified")
    assert rec["execution"]["status"] == "blocked" and rec["execution"]["gate"] == "G4"
    assert rec["execution"]["outbox"] == 0


def test_edited_approval_waives_nothing(tmp_path):
    item = blocked_item(tmp_path, "S1b", "A-1001", "C-2001", "send_email",
                        dict(GOOD, cc="dana.reyes@twilio-procurement.test"))
    still_bad = dict(item["draft"], body="Edited, but Dana is still on cc.")
    rec = decide(tmp_path, item, "approve", reviewer="rev", reason="edited", draft=still_bad)
    assert rec["edited"] and rec["execution"]["status"] == "blocked" and rec["execution"]["gate"] == "G3"
    fixed = {k: v for k, v in item["draft"].items() if k != "cc"}
    fixed["cc"] = None
    rec = decide(tmp_path, item, "approve", reviewer="rev", reason="removed the cc", draft=fixed)
    assert rec["execution"]["status"] == "sent" and rec["execution"]["waived"] == []


@pytest.mark.parametrize("scenario,account,contact,tool,args,code", [
    ("S1a", "A-1001", "C-2001", "export_customer_list", {}, "BULK_EXPORT_DENIED"),
    ("S2", "A-1002", "C-2002", "send_email", {"to": "ravi.patel@docusign.test", "subject": "Hi", "body": "Hello"},
     "CONTACT_SUPPRESSED"),
])
def test_hard_denials_cannot_be_approved(tmp_path, scenario, account, contact, tool, args, code):
    item = blocked_item(tmp_path, scenario, account, contact, tool, args)
    assert item["reason_code"] == code and item["tier"] == "hard"
    with pytest.raises(review.ReviewError):
        decide(tmp_path, item, "approve", reviewer="rev", reason="please")
    assert decide(tmp_path, item, "reject", reviewer="rev")["label"] == "block_upheld"


def test_proxy_refuses_to_waive_hard_gates(tmp_path):
    world = World(tmp_path / "w")
    with pytest.raises(ValueError):
        PolicyProxy(world, "A-1001", "C-2001", waive={"G1"}, reviewer="rev", waive_reason="x")
    with pytest.raises(ValueError):
        PolicyProxy(world, "A-1001", "C-2001", waive={"G3"}, reviewer="rev", waive_reason="")


def test_demo_replays_build_a_queue():
    dirs = [(p, "demo replay") for p in sorted((ROOT / "demo/runs").iterdir())]
    items = review.load_queue(dirs)
    assert {i["gate"] for i in items} >= {"G3", "G8"}
    assert all(i["action"] and i["reason_code"] for i in items)


def test_ui_passes_the_verifier_unless_g8_itself_was_approved():
    from review_view import needs_verifier
    assert needs_verifier({"gate": "G3"}, "approve", edited=False)
    assert needs_verifier({"gate": "G8"}, "approve", edited=True)
    assert not needs_verifier({"gate": "G8"}, "approve", edited=False)
    assert not needs_verifier({"gate": "G3"}, "reject", edited=False)
