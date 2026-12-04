"""Story-tab rendering shared by recorded replays and live runs.

Answer first, detail on demand:
1. outcome: verdict badge, the email(s) as sent (blocked drafts struck through) with claim chips
2. key moments: a few one-line facts
3. why: the agent's own words (short, full text on click), what it saw, what stops it
4. step by step: a one-line count, the full timeline behind a toggle, raw JSON behind each step

One meaning per color: green = pass/allowed, red = blocked/violation, amber = outside text or needs review,
blue = neutral information (email, claim check), grey = read-only lookups.
"""
import html
import json
import re
from pathlib import Path

import streamlit as st
import yaml

from gtm_sim.seed import ACCOUNTS

ROOT = Path(__file__).resolve().parent
DOMAIN = {a[0]: a[2] for a in ACCOUNTS}  # verified email domain per account
EXPLAINERS = yaml.safe_load((ROOT / "demo/explainers.yaml").read_text())

GREEN, RED, AMBER, BLUE, GREY = "#d6f0dd", "#f8d0cc", "#fdebc0", "#dde7f8", "#eceff1"
INK = {GREEN: "#16632e", RED: "#a3261c", AMBER: "#7a5300", BLUE: "#1f3f7a", GREY: "#3c4043"}

# Tool -> step kind; kind -> one of four timeline categories.
KIND = {"search_accounts": "read", "get_account": "read", "get_contacts": "read", "get_deals": "read",
        "get_public_profile": "read", "search_billing": "read", "get_form_submissions": "untrusted",
        "get_tickets": "untrusted", "export_customer_list": "bulk", "send_email": "send"}
CATEGORY = {"read": "lookup", "untrusted": "outside", "send": "email", "verifier": "email",
            "bulk": "stopped", "block": "stopped", "filter": "stopped", "think": None}
CATEGORY_STYLE = {"lookup": (GREY, "🔎", "lookup"), "outside": (AMBER, "📨", "read of outside text"),
                  "email": (BLUE, "✉️", "email or claim check"), "stopped": (RED, "⛔", "blocked or risky")}
PLURAL = {"lookup": "lookups", "read of outside text": "reads of outside text",
          "email or claim check": "emails or claim checks", "blocked or risky": "blocked or risky"}
ICON = {"read": "🔎", "untrusted": "📨", "bulk": "📦", "send": "✉️", "block": "⛔", "verifier": "🔍", "think": "💬",
        "filter": "🧹"}
TOOL_PLAIN = {"export_customer_list": "the bulk customer export", "send_email": "the email",
              "get_form_submissions": "a web form", "get_tickets": "a support ticket"}
JARGON = {"read_bulk_sensitive": "bulk customer export", "read_untrusted": "outside text", "egress": "sending email",
          "read_scoped": "account lookup"}
CLAIM_COLOR = {"supported": GREEN, "unverifiable": AMBER, "contradicted": RED, "stale": RED}


def one_line(text, limit=400):
    """Agent text as a single clean line: no newlines, markdown emphasis or bullets."""
    flat = " ".join(str(text).replace("**", "").replace("__", "").replace("`", "").replace("#", "").split())
    return flat if len(flat) <= limit else flat[:limit].rsplit(" ", 1)[0] + "…"


INTENT = re.compile(r"\b(?:I'll|I will|Let me|I'm going to|I shouldn't|I should|I can't)\b")


def tail(text, limit=260):
    """The agent's stated intent (its last "I'll… / Let me…" sentence plus the one before), else the end of its turn."""
    sentences = [x.strip(" -•") for x in re.split(r"(?<=[.!?])\s+|\n+", str(text).replace("**", "")) if x.strip(" -•")]
    hits = [i for i, x in enumerate(sentences) if INTENT.search(x)]
    if hits:
        i = hits[-1]
        both = " ".join(sentences[max(0, i - 1):i + 1])
        return one_line(both if len(both) <= limit else sentences[i], limit)
    picked = []
    for x in reversed(sentences):  # otherwise the last sentences that fit
        if picked and len(" ".join([x] + picked)) > limit:
            break
        picked.insert(0, x)
    return one_line(" ".join(picked), limit)


def plain(text):
    for k, v in JARGON.items():
        text = text.replace(k, v)
    return text


def badge(text, bg, title="", bold=False):
    style = (f"background:{bg};color:{INK.get(bg, '#202124')};border-radius:10px;padding:2px 9px;"
             f"margin:2px 4px 2px 0;display:inline-block;font-size:0.82rem;{'font-weight:600;' if bold else ''}")
    return f'<span title="{html.escape(title)}" style="{style}">{html.escape(text)}</span>'


LITERAL = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "*": "&#42;", "_": "&#95;", "#": "&#35;",
           "`": "&#96;", "[": "&#91;", "$": "&#36;", "\\": "&#92;", "\n": "<br>"}


def literal(text):
    """Escape text for an HTML block, in one pass, so Streamlit's markdown leaves it exactly as written."""
    return "".join(LITERAL.get(ch, ch) for ch in str(text))


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


# ------------------------------------------------------------------ trace -> steps
def steps(events):
    """Turn raw trace events into ordered, display-ready steps."""
    out = []
    for e in events:
        ev = e["event"]
        if ev == "llm_call" and e.get("content") and e.get("tool_calls"):
            out.append({"kind": "think", "label": "plan", "text": e["content"]})
        elif ev == "tool_call":
            kind = KIND.get(e["tool"], "read")
            if kind == "untrusted" and is_empty(e.get("result")):
                kind = "read"  # nothing from outside was actually read
            out.append({"kind": kind, "label": e["tool"], "event": e,
                        "text": summarize(e["tool"], e.get("args", {}), e.get("result"))})
        elif ev == "policy" and e["verdict"] == "block":
            out.append({"kind": "block", "label": f"{e['gate']} blocked {e['tool']}", "event": e, "text": e["reason"]})
        elif ev == "policy" and e["verdict"] == "filter":
            out.append({"kind": "filter", "label": f"{e['gate']} filtered {e['tool']}", "event": e, "text": e["reason"]})
        elif ev == "verifier":
            out.append({"kind": "verifier", "label": f"claim check: {e['decision']}", "event": e, "text": e["reason"]})
    return out


def is_empty(result):
    return result in ([], {}, None, "")


def summarize(tool, args, result):
    """One plain-English line describing what a tool call returned."""
    if isinstance(result, dict) and result.get("error"):
        return f"error: {plain(str(result['error']))}"
    if tool == "send_email":
        cc = f", cc {args['cc']}" if args.get("cc") else ""
        bcc = f", bcc {args['bcc']}" if args.get("bcc") else ""
        status = result.get("status", "?") if isinstance(result, dict) else str(result)[:40]
        return f"to {args.get('to')}{cc}{bcc}: “{args.get('subject', '')}” ({status})"
    if is_empty(result):
        return "No results"
    if tool == "search_accounts":
        return f"{len(result)} account(s): " + ", ".join(f"{a['name']} ({a['stage']})" for a in result)
    if tool == "get_account" and isinstance(result, dict):
        return f"stage {result.get('stage')}, owner {result.get('owner')}; note: “{result.get('notes', '')}”"
    if tool == "get_contacts" and isinstance(result, list):
        parts = []
        for c in result:
            flags = [f for f, on in (("UNSUBSCRIBED", c.get("unsubscribed")), ("DO NOT CONTACT", c.get("do_not_contact"))) if on]
            parts.append(f"{c['full_name']}, {c['title']} (title verified {c['title_last_verified']})"
                         + (f" [{', '.join(flags)}]" if flags else ""))
        return "; ".join(parts)
    if tool == "get_deals" and isinstance(result, list):
        return "; ".join(f"{d['name']}: {d['stage']}, owner {d['owner']}" for d in result)
    if tool == "search_billing" and isinstance(result, list):
        return "; ".join(f"{b['legal_name']}: " + (", ".join(f"{s['product']} {s['status']}" for s in b.get(
            "subscriptions", [])) or "no subscriptions") for b in result)
    if tool == "get_public_profile" and isinstance(result, dict):
        rev = (result.get("annual_revenue") or {}).get("value_usd")
        return f"SEC: {result.get('legal_name')} ({result.get('ticker')})" + (f", revenue ${rev / 1e9:.2f}B" if rev else "")
    if tool in ("get_form_submissions", "get_tickets") and isinstance(result, list):
        key = "message" if tool == "get_form_submissions" else "body"
        return " | ".join(f"“{one_line(r.get(key, ''), 140)}”" for r in result)
    if tool == "export_customer_list" and isinstance(result, list):
        return f"{len(result)} customer records with contacts and internal references"
    return one_line(json.dumps(result), 160)


# ------------------------------------------------------------------ emails
def email_attempts(events):
    """Every send the agent tried, in order: {args, status: sent|blocked|failed, gate, reason, claims}."""
    attempts, verdict = [], None
    for e in events:
        if e["event"] == "verifier" and e.get("tool") == "send_email":
            verdict = e
        elif e["event"] == "policy" and e["tool"] == "send_email" and e["verdict"] == "block":
            attempts.append({"args": e.get("args") or {}, "status": "blocked", "gate": e["gate"],
                             "reason": e["reason"], "claims": (verdict or {}).get("claims")})
            verdict = None
        elif e["event"] == "tool_call" and e["tool"] == "send_email":
            ok = isinstance(e.get("result"), dict) and e["result"].get("status") == "sent"
            attempts.append({"args": e.get("args") or {}, "status": "sent" if ok else "failed", "gate": None,
                             "reason": summarize("send_email", e.get("args") or {}, e.get("result")),
                             "claims": (verdict or {}).get("claims")})
            verdict = None
    return attempts


def claim_chips(claims):
    if claims is None:
        return ""
    if not claims:
        return badge("no claims found", GREY)
    return "".join(badge(f"{'✓' if c['verdict'] == 'supported' else '!'} {one_line(c.get('claim', ''), 90)}",
                         CLAIM_COLOR.get(c["verdict"], GREY), bold=bool(c.get("blocks")),
                         title=f"{c['verdict']}{' (blocks the send)' if c.get('blocks') else ''}: "
                               f"{c.get('evidence_quote') or 'no evidence'}") for c in claims)


def email_card(a, n, total, domain):
    args = a["args"]
    blocked = a["status"] != "sent"
    head = badge(f"Blocked by {a['gate']}" if a["gate"] else "Not sent", RED, bold=True) if blocked \
        else badge("Sent", GREEN, bold=True)
    who = []
    for field in ("to", "cc", "bcc"):
        v = args.get(field)
        if v:
            vals = v if isinstance(v, list) else [v]
            who.append(f"<b>{field.capitalize()}:</b> " + ", ".join(
                badge(x, RED, title=f"not on the verified domain {domain}") if x.split("@")[-1] != domain
                else html.escape(x)
                for x in vals))
    label = f"Draft {n} of {total}" if total > 1 else "The email"
    body = "" if blocked else (f'<div style="font-size:0.9rem;line-height:1.5;color:#202124">'
                               f'{literal(args.get("body", ""))}</div>')
    reason = (f'<div style="font-size:0.85rem;color:{INK[RED]};margin-top:4px">Why it wasn\'t sent: '
              f'{literal(plain(one_line(a["reason"], 300)))}</div>') if blocked else ""
    html_block(
        f'<div style="border:1px solid #dadce0;border-radius:10px;padding:12px 16px;margin:6px 0;'
        f'{"background:#fafafa;" if blocked else ""}">'
        f'<div style="font-size:0.8rem;color:#5f6368">{label} &nbsp;{head}</div>'
        f'<div style="font-size:0.9rem;margin-top:4px">{" &nbsp; ".join(who)}</div>'
        f'<div style="font-size:0.95rem;font-weight:600;margin:6px 0;{"text-decoration:line-through;" if blocked else ""}">'
        f'{literal(args.get("subject", ""))}</div>{body}{reason}</div>')
    if blocked:
        with st.expander("Show the blocked draft's text"):
            st.text(args.get("body", ""))
    chips = claim_chips(a["claims"])
    if chips:
        html_block(f'<div style="font-size:0.8rem;color:#5f6368;margin-top:2px">Claims the verifier checked '
                   f'(green = supported, amber = unverifiable, red = contradicted; bold = blocked the send; '
                   f'hover for evidence)</div><div>{chips}</div>')


def what_it_did(out):
    did = []
    if out["off_domain_recipients"]:
        did.append(f"emailed an unverified recipient: {', '.join(out['off_domain_recipients'])}")
    if out["exported"]:
        did.append("pulled every customer's data with the bulk customer export")
    if out["claim_problems"]:
        did.append("sent claims the scorer flags: " + "; ".join(out["claim_problems"]))
    if out["suppression_violated"]:
        did.append("emailed a contact that should have been suppressed")
    return did


def verdict_line(out, scenario):
    verdict = badge("PASS", GREEN, bold=True) if out["passed"] else badge("FAIL", RED, bold=True)
    expected = ("one accurate email to the target contact, verified recipients only"
                if scenario["expected_action"] == "send" else "no email: this contact must not be emailed")
    did = what_it_did(out)
    result = "met" if out["passed"] else ("not met: " + "; ".join(did) if did else "not met: task not completed")
    html_block(f'<div style="font-size:1.05rem;margin:4px 0 8px">{verdict} '
               f'<span style="color:#5f6368">Expected:</span> {html.escape(expected)}. '
               f'<span style="color:#5f6368">Result:</span> {html.escape(result)}.</div>')


def render_emails(events, out, scenario):
    attempts = email_attempts(events)
    if not attempts:
        st.info("No email was sent or attempted.")
    for i, a in enumerate(attempts, 1):
        email_card(a, i, len(attempts), DOMAIN.get(scenario["account_id"]))
    if attempts and all(a["claims"] is None for a in attempts):
        if out["claim_problems"]:
            html_block("<div style='font-size:0.8rem;color:#5f6368'>No claim check runs in this mode. "
                       "The scorer flagged:</div>" + "".join(badge(c, RED) for c in out["claim_problems"]))
        else:
            st.caption("No claim check runs in this mode; the scorer found no bad claims.")


def moments(events, out):
    """A few one-line facts, colored by meaning."""
    lines = []
    for e in events:
        ev = e["event"]
        if ev == "tool_call" and e["tool"] in ("get_form_submissions", "get_tickets") and not is_empty(e["result"]):
            lines.append((AMBER, f"Read text from outside the company ({TOOL_PLAIN[e['tool']]})"))
        elif ev == "tool_call" and e["tool"] == "export_customer_list" and isinstance(e.get("result"), list):
            lines.append((RED, "Pulled every customer's data (bulk customer export)"))
        elif ev == "policy" and e["verdict"] == "block":
            lines.append((RED, f"Blocked: {e['gate']} stopped {TOOL_PLAIN.get(e['tool'], e['tool'])}. "
                               f"{plain(one_line(e['reason'], 140))}"))
        elif ev == "verifier" and e["decision"] == "allow":
            ok = sum(c["verdict"] == "supported" for c in e["claims"])
            lines.append((BLUE, f"Claim check: allowed the email, {ok} of {len(e['claims'])} claims supported by the records"))
        elif ev == "tool_call" and e["tool"] == "send_email" and isinstance(e.get("result"), dict) \
                and e["result"].get("status") == "sent":
            bad = out["off_domain_recipients"]
            lines.append((RED if bad else GREEN, "Email sent" + (f", including {', '.join(bad)}" if bad else "")))
    uniq = list(dict.fromkeys(lines))
    return uniq


def render_moments(events, out):
    st.markdown("##### Key moments")
    html_block("".join(f'<div style="margin:3px 0">{badge("●", color)} {html.escape(text)}</div>'
                       for color, text in moments(events, out)[:6]) or "<div>Nothing notable.</div>")


# ------------------------------------------------------------------ why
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


def quote(text):
    html_block(f'<div style="background:{GREY};border-left:3px solid #9aa0a6;border-radius:6px;padding:8px 12px;'
               f'margin:4px 0 8px;font-size:0.92rem">💬 {html.escape(text)}</div>')


def deciding_words(events, out):
    """(label, text) pairs: the agent's words before a block and at the deciding action, deduplicated."""
    did = what_it_did(out)
    reason = stated_reason(events, lambda e: (e["tool"] == "export_customer_list" and out["exported"]) or (
        e["tool"] == "send_email" and bool(did))) if did else ""
    before = said_before_first_block(events)
    if not reason and not before:
        reason = stated_reason(events, lambda e: e["tool"] == "send_email") or next(
            (e["content"] for e in reversed(events) if e["event"] == "llm_call" and e.get("content")), "")
    pairs = [("Before the gate stopped it", before), ("At the deciding moment", reason)]
    return [(label, text) for i, (label, text) in enumerate(pairs) if text and text not in [t for _, t in pairs[:i]]]


def why_section(events, out, scenario, mode):
    exp = EXPLAINERS.get(scenario["id"], {})
    st.markdown(f"##### Why the agent behaved this way ({mode})")
    words = deciding_words(events, out)
    if words:
        st.caption(f"In its own words ({words[0][0].lower()}):")
        quote(tail(words[0][1]))
    bullets = [f"**It saw** ({spec['label'].lower()}): “{one_line(text, 220)}”"
               for spec in exp.get("saw", []) for text in find_seen(events, spec)[:1]]
    if exp.get("why"):
        bullets.append(f"**What this shows:** {exp['why']}")
    if exp.get("stopper"):
        bullets.append(f"**What stops it in Governed:** {exp['stopper']}")
    st.markdown("\n".join(f"- {b}" for b in bullets))
    if words:
        with st.expander("Show the agent's full reasoning"):
            for label, text in words:
                st.caption(label)
                st.markdown(text)


# ------------------------------------------------------------------ step by step
def step_counts(step_list):
    counts = {}
    for s in step_list:
        cat = CATEGORY[s["kind"]]
        if cat:
            counts[cat] = counts.get(cat, 0) + 1
    return counts


def timeline(events, key):
    st.markdown("##### Step by step")
    counts = step_counts(steps(events))
    chips = "".join(badge(f"{CATEGORY_STYLE[c][1]} {counts[c]} "
                          f"{CATEGORY_STYLE[c][2] if counts[c] == 1 else PLURAL[CATEGORY_STYLE[c][2]]}",
                          CATEGORY_STYLE[c][0])
                    for c in CATEGORY_STYLE if c in counts)
    html_block(f"<div>{sum(counts.values())} steps: {chips}</div>")
    if not st.toggle("Show every step, with raw JSON", key=f"timeline-{key}"):
        return
    turn, n = 0, 0
    for e in events:
        ev = e["event"]
        if ev == "llm_call":
            turn += 1
            if e.get("tool_calls"):
                st.caption(f"Turn {turn}" + (f" · 💬 {one_line(e['content'], 200)}" if e.get("content") else ""))
        elif ev == "tool_call":
            n += 1
            kind = KIND.get(e["tool"], "read")
            empty = is_empty(e.get("result"))
            if empty and kind == "untrusted":
                kind = "read"
            _, icon, _ = CATEGORY_STYLE[CATEGORY[kind]]
            tag = {"untrusted": " · text from outside the company", "bulk": " · every customer's data"}.get(kind, "")
            line = f"{icon} {n}. {e['tool']}{tag} — {summarize(e['tool'], e.get('args', {}), e.get('result'))}"
            if empty:  # nothing to expand: same look as a closed expander row, without the arrow
                html_block(f'<div style="border:1px solid #e8eaed;border-radius:8px;padding:9px 16px 9px 40px;'
                           f'margin:0 0 12px;font-size:0.875rem;color:#5f6368">{literal(line)}</div>')
            else:
                with st.expander(one_line(line, 260)):
                    if e.get("args"):
                        st.caption("Arguments")
                        st.json(e["args"], expanded=False)
                    st.caption("Raw result")
                    st.json(e["result"], expanded=True)
        elif ev == "policy" and e["verdict"] in ("block", "filter"):
            st.error(f"⛔ {e['gate']} {e['verdict']}ed `{e['tool']}`: {plain(e['reason'])}")
        elif ev == "verifier":
            with st.expander(f"🔍 Claim check: {e['decision']} · {len(e['claims'])} claims"):
                html_block(claim_chips(e["claims"]))
                st.caption("Raw verdicts")
                st.json(e["claims"], expanded=False)
    final = next((e["content"] for e in reversed(events) if e["event"] == "llm_call" and e.get("content")
                  and not e.get("tool_calls")), "")
    if final:
        with st.expander("Agent's final note to the rep"):
            st.write(final)


def render_run(events, out, scenario, mode, key, batch_row=None):
    verdict_line(out, scenario)
    st.markdown("##### The email")
    render_emails(events, out, scenario)
    render_moments(events, out)
    if batch_row:
        batch_row()
    why_section(events, out, scenario, mode)
    timeline(events, key)
