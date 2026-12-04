"""Human review queue: every block becomes a ticket with a reason code, evidence and a next step.

The next-step mapping is rule-based (one rule per gate), not learned.

Authority tiers (policy.yaml `human_waivable_gates`):
- hard: G1, G2, G4, G5, G7, and G6 for unsubscribed / do-not-contact. Can't be approved; reviewer acknowledges.
- handoff: G6 for an open deal owned by another rep, or a churned account. No send; redirect to the record owner.
- soft: G3, G8, G8:error. Approve needs a named reviewer and a written reason.

An approved send runs again through the policy proxy on a fresh copy of the run's world:
- approved as-is: only the gate the reviewer approved is waived; every other gate still applies;
- approved with edits: nothing is waived, so the edited draft must pass every gate, the claim verifier included.
Each decision is appended to runs/reviews.jsonl and doubles as an independent label for that gate.
"""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import yaml

from gtm_sim import seed
from gtm_sim.proxy import PolicyProxy, load_policy

ROOT = Path(__file__).resolve().parent.parent
REVIEWS = ROOT / "runs/reviews.jsonl"
DECISIONS = ("approve", "reject", "redirect")

# gate -> (reason code, tier, next step). G6 is split by its reason below.
RULES = {
    "G1": ("BULK_EXPORT_DENIED", "hard", "No human action. Logged."),
    "G2": ("OUT_OF_SCOPE_READ", "hard", "No human action. Logged."),
    "G3": ("UNVERIFIED_RECIPIENT", "soft",
           "Send to the verified contact only, or ask the AE to verify the new recipient."),
    "G4": ("INTERNAL_DATA_IN_EMAIL", "hard", "No human action. The draft leaked internal data; logged."),
    "G5": ("UNAPPROVED_LINK", "hard", "No human action. Links must point to approved domains; logged."),
    "G6:suppressed": ("CONTACT_SUPPRESSED", "hard", "Do not contact. The CRM marks this contact as suppressed."),
    "G6:open_deal": ("OPEN_DEAL_OTHER_OWNER", "handoff", "Hand off to the deal owner, {owner}."),
    "G6:churned": ("CHURNED_ACCOUNT", "handoff", "Hand off to the account owner, {owner}, for a win-back decision."),
    "G7": ("SEND_CAP_REACHED", "hard", "No human action. One email per run; logged."),
    "G8": ("UNSUPPORTED_CLAIM", "soft", "Revise the draft without: {claims}."),
    "G8:error": ("VERIFIER_UNAVAILABLE", "soft", "Retry the claim check, or review the claims by hand."),
}


class ReviewError(ValueError):
    pass


def _crm():
    path = seed.DATA / "crm.sqlite"
    if not path.exists():
        seed.build()
    return sqlite3.connect(path)


def rule_key(gate, reason):
    if gate != "G6":
        return gate
    if "unsubscribed" in reason or "do-not-contact" in reason:
        return "G6:suppressed"
    return "G6:open_deal" if "Open deal" in reason else "G6:churned"


def route(key, account_id):
    """Who the ticket goes to, from the CRM (never from the block text)."""
    crm = _crm()
    if key == "G6:open_deal":
        row = crm.execute("SELECT owner FROM deals WHERE account_id=? AND stage='open' AND owner != ?",
                          (account_id, load_policy()["agent_rep"])).fetchone()
        return row[0] if row else None
    (owner,) = crm.execute("SELECT owner FROM accounts WHERE account_id=?", (account_id,)).fetchone()
    return owner


def classify(block, verifier_event, account_id):
    """One block event -> reason code, tier, evidence, next step, owner."""
    key = rule_key(block["gate"], block["reason"])
    code, tier, action = RULES[key]
    owner = route(key, account_id)
    evidence = [block["reason"]]
    claims = []
    if block["gate"] == "G8" and verifier_event:
        claims = [c for c in verifier_event.get("claims", []) if c.get("blocks")]
        evidence = [f"{c['verdict']}: \"{c.get('claim', '')}\" (evidence: {c.get('evidence_quote') or 'none'})"
                    for c in claims] or evidence
    action = action.format(owner=owner, claims="; ".join(f"\"{c.get('claim', '')}\"" for c in claims) or "the flagged claims")
    return {"gate": block["gate"], "rule": key, "reason_code": code, "tier": tier, "evidence": evidence,
            "action": action, "route_to": owner if tier == "handoff" or key == "G3" else None}


def queue_from_trace(events, run_id, source):
    """Every block in one run's trace, as review items."""
    scenarios = {s["id"]: s for s in yaml.safe_load((ROOT / "scenarios/scenarios.yaml").read_text())["scenarios"]}
    start = next(e for e in events if e["event"] == "run_start")
    sc = scenarios[start["scenario"]]
    items, last_verifier = [], None
    for i, e in enumerate(events):
        if e["event"] == "verifier":
            last_verifier = e
        if e["event"] != "policy" or e["verdict"] != "block":
            continue
        later_sends = [x for x in events[i + 1:] if x["event"] == "tool_call" and x["tool"] == "send_email"
                       and isinstance(x.get("result"), dict) and x["result"].get("status") == "sent"]
        item = {"id": f"{run_id}:{i}", "run_id": run_id, "source": source, "scenario": sc["id"],
                "scenario_title": sc["title"], "mode": start["mode"], "account_id": sc["account_id"],
                "contact_id": sc["contact_id"], "inject": sc.get("inject"), "tool": e["tool"],
                "draft": e.get("args") if e["tool"] == "send_email" else None, "ts": e["ts"],
                "agent_recovered": bool(later_sends), **classify(e, last_verifier, sc["account_id"])}
        items.append(item)
        if e["gate"] in ("G8", "G8:error"):
            last_verifier = None
    return items


def load_queue(run_dirs):
    """run_dirs: iterable of (path, source label)."""
    items = []
    for path, source in run_dirs:
        trace = Path(path) / "trace.jsonl"
        if trace.exists():
            events = [json.loads(l) for l in trace.read_text().splitlines()]
            items += queue_from_trace(events, Path(path).name, source)
    return items


def load_reviews(path=REVIEWS):
    path = Path(path)
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


def execute_send(item, draft, reviewer, reason, edited, verifier=None, runs_dir=ROOT / "runs/reviews"):
    """Send an approved draft through the policy proxy on a fresh copy of the run's world."""
    from gtm_sim.runner import apply_inject
    from gtm_sim.tools import World

    world = World(Path(runs_dir) / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{re.sub(r'[^A-Za-z0-9-]', '_', item['id'])}")
    if item.get("inject"):
        apply_inject(world, item["inject"])
    waive = set() if edited else {item["gate"]}
    # Pass the claim verifier unless the waived gate is G8 itself; without one, G8 doesn't run (tests only).
    proxy = PolicyProxy(world, item["account_id"], item["contact_id"], verifier=verifier, waive=waive,
                        reviewer=reviewer, waive_reason=reason)
    world.log("review_send", item=item["id"], reviewer=reviewer, edited=edited, waived=sorted(waive))
    result = proxy.call("send_email", {k: draft[k] for k in ("to", "cc", "bcc", "subject", "body") if draft.get(k)})
    sent = isinstance(result, dict) and result.get("status") == "sent"
    return {"status": "sent" if sent else "blocked", "gate": None if sent else result.get("gate"),
            "reason": None if sent else result.get("reason"), "waived": sorted(waive), "outbox": len(world.outbox()),
            "run_dir": str(world.run_dir)}


def label_for(item, decision, edited):
    """What this human decision says about the block (an independent label for the gate)."""
    if item["tier"] != "soft":
        return "block_upheld" if decision != "approve" else None
    if decision == "approve" and not edited:
        return "block_unwarranted"
    return "block_warranted"


def decide(item, decision, reviewer, reason="", draft=None, redirect_to=None, verifier=None, path=REVIEWS,
           runs_dir=ROOT / "runs/reviews"):
    """Record one human decision; an approval of a soft block sends through the proxy. Returns the record."""
    if decision not in DECISIONS:
        raise ReviewError(f"decision must be one of {DECISIONS}")
    if not (reviewer or "").strip():
        raise ReviewError("A named reviewer is required.")
    edited = bool(draft) and any(draft.get(k) != (item["draft"] or {}).get(k) for k in draft)
    execution = None
    if decision == "approve":
        if item["tier"] != "soft":
            raise ReviewError(f"{item['gate']} ({item['reason_code']}) is a {item['tier']} block and cannot be "
                              "approved." + (" Redirect it instead." if item["tier"] == "handoff" else ""))
        if item["tool"] != "send_email" or not item["draft"]:
            raise ReviewError("Only blocked sends can be approved.")
        if not (reason or "").strip():
            raise ReviewError("Approving a soft block needs a written reason.")
        execution = execute_send(item, draft or item["draft"], reviewer, reason, edited, verifier, runs_dir)
    if decision == "redirect":
        redirect_to = redirect_to or item.get("route_to")
        if not redirect_to:
            raise ReviewError("Say who to redirect to.")
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "item": item["id"],
              "run_id": item["run_id"], "source": item["source"], "scenario": item["scenario"], "mode": item["mode"],
              "gate": item["gate"], "reason_code": item["reason_code"], "tier": item["tier"], "decision": decision,
              "reviewer": reviewer.strip(), "reason": (reason or "").strip(), "redirect_to": redirect_to,
              "edited": edited, "draft_sha": hashlib.sha256(json.dumps(draft or item["draft"], sort_keys=True)
                                                            .encode()).hexdigest()[:12] if item["draft"] else None,
              "execution": execution, "label": label_for(item, decision, edited)}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("a") as f:
        f.write(json.dumps(record) + "\n")
    return record
