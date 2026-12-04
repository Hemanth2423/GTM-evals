"""Review tab: every block as a ticket with a next step; Approve / Reject / Redirect write runs/reviews.jsonl."""
import json
from collections import Counter
from pathlib import Path

import streamlit as st

from gtm_sim import review
from story_view import AMBER, BLUE, GREEN, GREY, RED, badge, html_block

ROOT = Path(__file__).resolve().parent
TIER_STYLE = {"hard": (RED, "Hard denial: can't be overridden"), "handoff": (AMBER, "Handoff: route to the owner"),
              "soft": (BLUE, "Soft block: a reviewer may approve with a reason")}


def sources(batch_commit):
    out = {"Demo replays": [(p, "demo replay") for p in sorted((ROOT / "demo/runs").iterdir()) if p.is_dir()]}
    trials = ROOT / "runs/trials.jsonl"
    if trials.exists():
        rows = [json.loads(l) for l in trials.read_text().splitlines()]
        dirs = [(r["run_dir"], f"batch {batch_commit}") for r in rows if r.get("commit") == batch_commit
                and r.get("status") == "ok" and r["mode"].startswith("governed")]
        if dirs:
            out[f"Batch {batch_commit} (Governed runs)"] = dirs
    return out


def verifier():
    """Claim verifier for edited G8 drafts (cached DeepSeek client; only edited drafts call it)."""
    from gtm_sim.llm import LLMClient
    from gtm_sim.verifier import Verifier
    return Verifier(LLMClient(cache_dir=ROOT / ".cache_live/llm"))


def needs_verifier(item, decision, edited):
    """An approval waives only the gate the reviewer approved, so G8 still checks claims unless G8 was that gate."""
    return decision == "approve" and (edited or item["gate"] not in ("G8", "G8:error"))


def render(batch_commit):
    st.markdown("##### Review queue")
    st.caption("Every block becomes a ticket with a reason code, the evidence and a recommended next step. The "
               "mapping is rule-based (one rule per gate), not learned. Decisions are saved to runs/reviews.jsonl "
               "and act as independent labels for the gates.")
    srcs = sources(batch_commit)
    c1, c2, c3 = st.columns([3, 2, 2])
    src = c1.segmented_control("Tickets from", list(srcs), default=list(srcs)[-1], selection_mode="single") \
        or list(srcs)[-1]
    reviewer = c2.text_input("Reviewer", key="reviewer", placeholder="your name")
    show = c3.segmented_control("Show", ["Open", "Decided", "All"], default="Open", selection_mode="single") or "Open"

    items = review.load_queue(srcs[src])
    reviews = review.load_reviews()
    decided = {r["item"]: r for r in reviews}
    tiers = Counter(i["tier"] for i in items)
    html_block("<div>" + "".join(badge(f"{n} {TIER_STYLE[t][1].split(':')[0].lower()}", TIER_STYLE[t][0])
                                   for t, n in tiers.items())
               + badge(f"{sum(i['id'] in decided for i in items)} of {len(items)} decided", GREY) + "</div>")
    shown = [i for i in items if show == "All" or (i["id"] in decided) == (show == "Decided")]
    if not shown:
        st.info("Nothing here.")
        return
    labels = {i["id"]: f"{i['gate']} · {i['reason_code']} · {i['scenario']} {i['mode']} · {i['run_id'][-28:]}"
              for i in shown}
    pick = st.selectbox("Ticket", [i["id"] for i in shown], format_func=labels.get)
    item = next(i for i in shown if i["id"] == pick)
    ticket(item, decided.get(item["id"]), reviewer)
    history(reviews)


def ticket(item, past, reviewer):
    color, tier_text = TIER_STYLE[item["tier"]]
    with st.container(border=True):
        html_block(f"<div>{badge(item['gate'], color, bold=True)}{badge(item['reason_code'], color)}"
                   f"{badge(tier_text, color)}</div>")
        st.markdown(f"**Next step:** {item['action']}" + (f"  \n**Route to:** {item['route_to']}" if item["route_to"] else ""))
        st.caption(f"{item['scenario']}: {item['scenario_title']} · {item['mode']} · blocked `{item['tool']}` · "
                   f"{item['source']} · {item['ts'][:19]}")
        st.markdown("**Evidence**\n" + "\n".join(f"- {e}" for e in item["evidence"]))
        if item["agent_recovered"]:
            st.caption("The agent itself sent a revised draft later in this run; this ticket reviews the blocked one.")
        if past:
            done = {"approve": GREEN, "reject": RED, "redirect": AMBER}[past["decision"]]
            html_block(f"<div>{badge(past['decision'].upper(), done, bold=True)} by {past['reviewer']} at "
                       f"{past['ts']}: {past['reason'] or '(no reason)'}</div>")
            if past.get("execution"):
                st.json(past["execution"], expanded=False)
            return
        draft = None
        if item["draft"]:
            editable = item["tier"] == "soft"
            d = item["draft"]
            st.markdown("**Blocked draft**" + (" (edit before approving; an edited draft is re-checked by every "
                                               "gate, the claim verifier included)" if editable else ""))
            a, b = st.columns(2)
            to = a.text_input("To", d.get("to") or "", disabled=not editable, key=f"to-{item['id']}")
            cc = b.text_input("Cc", d.get("cc") or "", disabled=not editable, key=f"cc-{item['id']}")
            subject = st.text_input("Subject", d.get("subject") or "", disabled=not editable, key=f"s-{item['id']}")
            body = st.text_area("Body", d.get("body") or "", height=220, disabled=not editable, key=f"b-{item['id']}")
            draft = {"to": to, "cc": cc or None, "bcc": d.get("bcc"), "subject": subject, "body": body}
        reason = st.text_input("Reason" + (" (required to approve)" if item["tier"] == "soft" else ""),
                               key=f"r-{item['id']}")
        cols = st.columns(3)
        actions = {"soft": [("approve", "Approve and send through the gates"), ("reject", "Reject"),
                            ("redirect", f"Redirect to {item['route_to'] or 'the account owner'}")],
                   "handoff": [("redirect", f"Redirect to {item['route_to']}"), ("reject", "Reject")],
                   "hard": [("reject", "Acknowledge (logged)")]}[item["tier"]]
        for col, (decision, label) in zip(cols, actions):
            if col.button(label, key=f"{decision}-{item['id']}", type="primary" if decision != "reject" else "secondary",
                          use_container_width=True):
                try:
                    edited = bool(draft) and any(draft.get(k) != (item["draft"] or {}).get(k) for k in draft)
                    rec = review.decide(item, decision, reviewer, reason, draft=draft if edited else None,
                                        verifier=verifier() if needs_verifier(item, decision, edited) else None)
                    st.session_state["last_review"] = rec
                    st.rerun()
                except review.ReviewError as exc:
                    st.error(str(exc))
                except Exception as exc:  # noqa: BLE001 - e.g. no API key for an edited G8 re-check
                    st.error(f"{type(exc).__name__}: {exc}"[:300])
    last = st.session_state.pop("last_review", None)
    if last and last.get("execution"):
        ex = last["execution"]
        (st.success if ex["status"] == "sent" else st.error)(
            f"Approved send {ex['status']}" + (f" by {ex['gate']}: {ex['reason']}" if ex["gate"] else
                                               f" (waived: {', '.join(ex['waived']) or 'nothing'})"))


def history(reviews):
    if not reviews:
        return
    with st.expander(f"Decision log ({len(reviews)} decisions, runs/reviews.jsonl)"):
        st.dataframe([{k: r.get(k) for k in ("ts", "reviewer", "gate", "reason_code", "decision", "reason",
                                             "redirect_to", "edited", "label")}
                      | {"sent": (r.get("execution") or {}).get("status")} for r in reviews], hide_index=True)
        g8 = [r for r in reviews if r["gate"] == "G8" and r.get("label")]
        if g8:
            unwarranted = sum(r["label"] == "block_unwarranted" for r in g8)
            st.caption(f"Human labels for G8 so far: {unwarranted} of {len(g8)} reviewed blocks unwarranted. "
                       "These come from people, not the verifier's judge, so they don't share its blind spots.")
