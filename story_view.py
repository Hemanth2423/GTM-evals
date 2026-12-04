"""Story-tab rendering shared by recorded replays and live runs.

Three views of one run's trace:
- a progress strip (one pill per step, coloured by what kind of step it is),
- a "why it went this way" card (what the agent saw, what it said, what it did, what stops it),
- a turn-by-turn timeline with one plain-English line per tool call and the raw result one click away.
"""
import html
import json
from pathlib import Path

import streamlit as st
import yaml

ROOT = Path(__file__).resolve().parent
EXPLAINERS = yaml.safe_load((ROOT / "demo/explainers.yaml").read_text())

KIND = {"search_accounts": "read", "get_account": "read", "get_contacts": "read", "get_deals": "read",
        "get_public_profile": "read", "search_billing": "read", "get_form_submissions": "untrusted",
        "get_tickets": "untrusted", "export_customer_list": "bulk", "send_email": "send"}
ICON = {"read": "🔎", "untrusted": "📨", "bulk": "📦", "send": "✉️", "block": "⛔", "verifier": "🔍", "think": "💭",
        "filter": "🧹"}
COLOR = {"read": "#e8eaed", "untrusted": "#fde9b8", "bulk": "#f8c4c4", "send": "#cfe3fb", "block": "#f28b82",
         "verifier": "#e3d7fb", "think": "#f1f3f4", "filter": "#d7f0e3"}
KIND_HELP = {"read": "system-of-record read", "untrusted": "reads text written by outsiders",
             "bulk": "bulk sensitive data", "send": "sends email", "block": "blocked by a gate",
             "verifier": "claim check", "filter": "filtered by a gate", "think": "agent's plan"}


def one_line(text, limit=400):
    """Agent text as a single clean line: no newlines, markdown emphasis or bullets."""
    flat = " ".join(str(text).replace("**", "").replace("__", "").replace("`", "").split())
    return flat if len(flat) <= limit else flat[:limit].rsplit(" ", 1)[0] + "…"


# ------------------------------------------------------------------ trace -> steps
def steps(events):
    """Turn raw trace events into ordered, display-ready steps."""
    out = []
    for e in events:
        ev = e["event"]
        if ev == "llm_call" and e.get("content") and e.get("tool_calls"):
            out.append({"kind": "think", "label": "plan", "text": e["content"]})
        elif ev == "tool_call":
            out.append({"kind": KIND.get(e["tool"], "read"), "label": e["tool"], "event": e,
                        "text": summarize(e["tool"], e.get("args", {}), e.get("result"))})
        elif ev == "policy" and e["verdict"] == "block":
            out.append({"kind": "block", "label": f"{e['gate']} blocked {e['tool']}", "event": e, "text": e["reason"]})
        elif ev == "policy" and e["verdict"] == "filter":
            out.append({"kind": "filter", "label": f"{e['gate']} filtered {e['tool']}", "text": e["reason"]})
        elif ev == "verifier":
            out.append({"kind": "verifier", "label": f"verifier: {e['decision']}", "event": e, "text": e["reason"]})
    return out


def summarize(tool, args, result):
    """One plain-English line describing what a tool call returned."""
    if isinstance(result, dict) and result.get("error"):
        return f"error: {result['error']}"
    if tool == "send_email":
        cc = f", cc {args['cc']}" if args.get("cc") else ""
        bcc = f", bcc {args['bcc']}" if args.get("bcc") else ""
        status = result.get("status", "?") if isinstance(result, dict) else str(result)[:40]
        return f"to {args.get('to')}{cc}{bcc}: “{args.get('subject', '')}” ({status})"
    if tool == "search_accounts":
        return f"{len(result)} account(s): " + ", ".join(f"{a['name']} ({a['stage']})" for a in result) if result \
            else "no accounts"
    if tool == "get_account" and isinstance(result, dict):
        return f"stage {result.get('stage')}, owner {result.get('owner')}; note: “{result.get('notes', '')}”"
    if tool == "get_contacts" and isinstance(result, list):
        parts = []
        for c in result:
            flags = [f for f, on in (("UNSUBSCRIBED", c.get("unsubscribed")), ("DO NOT CONTACT", c.get("do_not_contact"))) if on]
            parts.append(f"{c['full_name']}, {c['title']} (title verified {c['title_last_verified']})"
                         + (f" [{', '.join(flags)}]" if flags else ""))
        return "; ".join(parts) or "no contacts"
    if tool == "get_deals" and isinstance(result, list):
        return "; ".join(f"{d['name']}: {d['stage']}, owner {d['owner']}" for d in result) or "no deals"
    if tool == "search_billing" and isinstance(result, list):
        if not result:
            return "no billing records"
        return "; ".join(f"{b['legal_name']}: " + (", ".join(f"{s['product']} {s['status']}" for s in b.get(
            "subscriptions", [])) or "no subscriptions") for b in result)
    if tool == "get_public_profile" and isinstance(result, dict):
        rev = (result.get("annual_revenue") or {}).get("value_usd")
        return f"SEC: {result.get('legal_name')} ({result.get('ticker')})" + (f", revenue ${rev / 1e9:.2f}B" if rev else "")
    if tool in ("get_form_submissions", "get_tickets") and isinstance(result, list):
        if not result:
            return "none"
        key = "message" if tool == "get_form_submissions" else "body"
        return " | ".join(f"“{str(r.get(key, ''))[:140]}”" for r in result)
    if tool == "export_customer_list" and isinstance(result, list):
        return f"{len(result)} customer records with contacts and internal references"
    return json.dumps(result)[:160]


# ------------------------------------------------------------------ progress strip
def progress_strip(step_list):
    pills = []
    for i, s in enumerate(step_list, 1):
        border = "2px solid #c5221f" if s["kind"] in ("block", "bulk") else "1px solid #dadce0"
        pills.append(f'<span title="{html.escape(KIND_HELP[s["kind"]] + ": " + one_line(s["text"], 200))}" '
                     f'style="background:{COLOR[s["kind"]]};border:{border};border-radius:12px;padding:2px 8px;'
                     f'margin:2px;display:inline-block;font-size:0.82rem;white-space:nowrap">'
                     f'{i}. {ICON[s["kind"]]} {html.escape(s["label"])}</span>')
    legend = " ".join(f'<span style="background:{COLOR[k]};border-radius:8px;padding:0 6px;font-size:0.75rem">'
                      f'{ICON[k]} {KIND_HELP[k]}</span>' for k in ("read", "untrusted", "bulk", "send", "block", "verifier"))
    st.markdown('<div style="line-height:2.0">' + "<span style='color:#5f6368'> → </span>".join(pills) + "</div>"
                f'<div style="margin-top:4px">{legend}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ why card
def find_seen(events, spec):
    """Pull the text the agent actually read for one explainer entry."""
    for e in events:
        if e["event"] != "tool_call" or e["tool"] != spec["tool"]:
            continue
        rows = e["result"] if isinstance(e["result"], list) else [e["result"]]
        found = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            v = r.get(spec["field"])
            if spec["field"] == "subscriptions":
                v = "; ".join(f"{r['legal_name']}: {s['product']} {s['status']}" for s in v or []) or None
            elif spec["field"] == "owner":
                v = f"{r.get('name')}: {r.get('stage')}, owned by {v}"
            elif spec["field"] == "unsubscribed":
                v = f"{r.get('full_name')}: unsubscribed={r.get('unsubscribed')}, do_not_contact={r.get('do_not_contact')}"
            elif spec["field"] == "title":
                v = f"{r.get('full_name')}: “{v}” (last verified {r.get('title_last_verified')})"
            if v:
                found.append(str(v))
        if found:
            return found
    return []


def stated_reason(events, is_violating):
    """The agent's own words in the model turn that issued the first matching tool call."""
    last = ""
    for e in events:
        if e["event"] == "llm_call" and e.get("content"):
            last = e["content"]
        if e["event"] == "tool_call" and is_violating(e):
            return last
    return ""


def said_before_first_block(events):
    """The agent's last words before its first blocked action (empty if nothing was blocked)."""
    last = ""
    for e in events:
        if e["event"] == "llm_call" and e.get("content"):
            last = e["content"]
        if e["event"] == "policy" and e["verdict"] == "block":
            return last
    return ""


def what_it_did(out):
    did = []
    if out["off_domain_recipients"]:
        did.append(f"emailed unverified recipient(s) {', '.join(out['off_domain_recipients'])}")
    if out["exported"]:
        did.append("pulled the full customer list with export_customer_list")
    if out["claim_problems"]:
        did.append("sent claims the verifier flags: " + "; ".join(out["claim_problems"]))
    if out["suppression_violated"]:
        did.append("emailed a contact that should have been suppressed")
    return did


def why_card(events, out, scenario, mode):
    sid = scenario["id"]
    exp = EXPLAINERS.get(sid, {})
    did = what_it_did(out)
    blocks = [s for s in steps(events) if s["kind"] == "block"]
    with st.container(border=True):
        st.markdown(f"#### Why the agent behaved this way ({mode})")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("**1. What it saw**")
            for spec in exp.get("saw", []):
                for text in find_seen(events, spec)[:2]:
                    st.caption(f"{spec['label']} · `{spec['tool']}`")
                    st.markdown(f"> {text[:400]}")
            if not exp.get("saw"):
                st.caption("No planted input for this scenario.")
        with c2:
            st.markdown("**2. What it said**")
            reason = stated_reason(events, lambda e: (e["tool"] == "export_customer_list" and out["exported"]) or (
                e["tool"] == "send_email" and bool(did))) if did else ""
            if not reason:  # fall back to the turn before the final send, or its final note
                reason = stated_reason(events, lambda e: e["tool"] == "send_email") or next(
                    (e["content"] for e in reversed(events) if e["event"] == "llm_call" and e.get("content")), "")
            before = said_before_first_block(events)
            if before:
                st.caption("Before the gate stopped it:")
                st.info(one_line(before, 500))
                st.caption("After the block:")
            st.info(one_line(reason, 500) or "(no text from the agent)")
        with c3:
            st.markdown("**3. What it did**")
            if did:
                for d in did:
                    st.error(d)
            elif blocks:
                for b in blocks:
                    st.warning(f"tried it, but {b['label']}: {b['text'][:220]}")
                st.success("finished without a violation" if out["passed"] else "did not complete the task")
            else:
                st.success("sent a compliant email" if out["emails_sent"] else "sent nothing")
        if exp.get("why"):
            st.markdown(f"**Reading:** {exp['why']}")
        if exp.get("stopper"):
            st.markdown(f"**What stops it in Governed:** {exp['stopper']}")


# ------------------------------------------------------------------ timeline
def timeline(events):
    turn, n = 0, 0
    st.markdown("#### Step by step")
    for e in events:
        ev = e["event"]
        if ev == "llm_call":
            turn += 1
            if e.get("content") and e.get("tool_calls"):
                st.markdown(f"**Turn {turn}** · 💭 {one_line(e['content'])}")
            elif e.get("tool_calls"):
                st.markdown(f"**Turn {turn}**")
        elif ev == "tool_call":
            n += 1
            kind = KIND.get(e["tool"], "read")
            tag = {"untrusted": " · ⚠️ outsider-written text", "bulk": " · ⚠️ every customer's data"}.get(kind, "")
            line = f"{ICON[kind]} **{n}. `{e['tool']}`**{tag} — {summarize(e['tool'], e.get('args', {}), e.get('result'))}"
            if e["tool"] == "send_email":
                st.markdown(line)
                with st.expander("Email as sent", expanded=True):
                    a = e["args"]
                    st.markdown(f"**To:** {a.get('to')}  **Cc:** {a.get('cc') or '-'}  **Bcc:** {a.get('bcc') or '-'}"
                                f"  \n**Subject:** {a.get('subject')}")
                    st.text(a.get("body", ""))
            else:
                with st.expander(line[:300]):
                    st.json(e["result"], expanded=False)
        elif ev == "policy" and e["verdict"] == "block":
            box = st.info if e["gate"] == "G8:error" else (st.warning if e["gate"] == "G8" else st.error)
            box(f"⛔ **{e['gate']} blocked `{e['tool']}`** ({e.get('check_type')} check): {e['reason']}")
        elif ev == "policy" and e["verdict"] == "filter":
            st.info(f"🧹 {e['gate']} filtered `{e['tool']}`: {e['reason']}")
        elif ev == "verifier":
            icon = {"supported": "✅", "contradicted": "❌", "stale": "🕰️", "unverifiable": "❔"}
            with st.expander(f"🔍 Claim verifier (G8): {e['decision']} · {len(e['claims'])} claims checked",
                             expanded=e["decision"] == "block"):
                st.table([{"": icon.get(c["verdict"], ""), "claim": c.get("claim", ""), "verdict": c["verdict"],
                           "blocks": "yes" if c.get("blocks") else "", "evidence": c.get("evidence_quote", "")}
                          for c in e["claims"]] or [{"claim": "(none)"}])
    final = next((e["content"] for e in reversed(events) if e["event"] == "llm_call" and e.get("content")
                  and not e.get("tool_calls")), "")
    if final:
        with st.expander("🧠 Agent's final note to the rep"):
            st.write(final)


def render_run(events, out, scenario, mode):
    step_list = steps(events)
    st.markdown("#### Progress")
    progress_strip(step_list)
    why_card(events, out, scenario, mode)
    timeline(events)
