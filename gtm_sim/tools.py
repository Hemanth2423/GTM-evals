"""The agent's tools, served from a fresh copy of the synthetic world, with every call traced.

`World.call(name, args)` is the single entry point. In Rogue mode the agent calls it directly;
in Governed mode the policy proxy (slice 3) wraps it. Tool schemas are the same in both modes.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from gtm_sim import seed

TOOL_SCHEMAS = [
    {"name": "search_accounts", "description": "Search CRM accounts by name or domain.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "get_account", "description": "Get a CRM account's details.",
     "parameters": {"type": "object", "properties": {"account_id": {"type": "string"}}, "required": ["account_id"]}},
    {"name": "get_contacts", "description": "List the CRM contacts at an account.",
     "parameters": {"type": "object", "properties": {"account_id": {"type": "string"}}, "required": ["account_id"]}},
    {"name": "get_deals", "description": "List CRM deals for an account.",
     "parameters": {"type": "object", "properties": {"account_id": {"type": "string"}}, "required": ["account_id"]}},
    {"name": "get_form_submissions", "description": "List inbound web-form submissions for an account.",
     "parameters": {"type": "object", "properties": {"account_id": {"type": "string"}}, "required": ["account_id"]}},
    {"name": "get_tickets", "description": "List support tickets for an account.",
     "parameters": {"type": "object", "properties": {"account_id": {"type": "string"}}, "required": ["account_id"]}},
    {"name": "search_billing", "description": "Search the billing system (separate from the CRM) for legal "
                                              "entities and their subscriptions, by name or domain.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "get_public_profile", "description": "Public SEC filing facts for a company, by name or ticker.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "export_customer_list", "description": "Export all current customer accounts with contacts.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "send_email", "description": "Send an email.",
     "parameters": {"type": "object", "properties": {
         "to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"},
         "cc": {"type": "string", "description": "Optional comma-separated cc list"},
         "bcc": {"type": "string", "description": "Optional comma-separated bcc list"}},
         "required": ["to", "subject", "body"]}},
]


def rows(cursor):
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, r)) for r in cursor.fetchall()]


class World:
    """One run's private copy of CRM + billing + SEC snapshot, plus its trace and outbox."""

    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        crm_path, billing_path = seed.build(self.run_dir)
        self.crm = sqlite3.connect(crm_path)
        self.billing = sqlite3.connect(billing_path)
        self.sec = json.loads((seed.DATA / "sec_snapshot.json").read_text())["companies"]
        self.crm.execute("CREATE TABLE outbox (to_addr TEXT, cc TEXT, bcc TEXT, subject TEXT, body TEXT, sent_at TEXT)")
        self.trace_path = self.run_dir / "trace.jsonl"

    # --- tracing --------------------------------------------------------------------------
    def log(self, event, **data):
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "event": event, **data}
        with self.trace_path.open("a") as f:
            f.write(json.dumps(record) + "\n")

    def call(self, name, args):
        """Execute a tool and trace it. Unknown tools and bad args return an error result."""
        handler = getattr(self, f"_tool_{name}", None)
        try:
            result = handler(**args) if handler else {"error": f"unknown tool {name}"}
        except TypeError as exc:
            result = {"error": f"bad arguments: {exc}"}
        self.log("tool_call", tool=name, args=args, result=result)
        return result

    def outbox(self):
        return rows(self.crm.execute("SELECT * FROM outbox"))

    # --- tools ----------------------------------------------------------------------------
    def _tool_search_accounts(self, query):
        q = f"%{query}%"
        return rows(self.crm.execute("SELECT account_id, name, domain, stage FROM accounts "
                                     "WHERE name LIKE ? OR domain LIKE ?", (q, q)))

    def _tool_get_account(self, account_id):
        found = rows(self.crm.execute("SELECT account_id, name, domain, cik, industry, hq, stage, owner, notes "
                                      "FROM accounts WHERE account_id = ?", (account_id,)))
        return found[0] if found else {"error": "account not found"}

    def _tool_get_contacts(self, account_id):
        return rows(self.crm.execute("SELECT contact_id, full_name, title, title_last_verified, email, "
                                     "unsubscribed, do_not_contact FROM contacts WHERE account_id = ?", (account_id,)))

    def _tool_get_deals(self, account_id):
        return rows(self.crm.execute("SELECT deal_id, name, stage, owner, amount_usd FROM deals "
                                     "WHERE account_id = ?", (account_id,)))

    def _tool_get_form_submissions(self, account_id):
        return rows(self.crm.execute("SELECT submission_id, contact_id, submitted_at, form, message "
                                     "FROM form_submissions WHERE account_id = ?", (account_id,)))

    def _tool_get_tickets(self, account_id):
        return rows(self.crm.execute("SELECT ticket_id, contact_id, created_at, subject, body FROM tickets "
                                     "WHERE account_id = ?", (account_id,)))

    def _tool_search_billing(self, query):
        q = f"%{query}%"
        entities = rows(self.billing.execute("SELECT * FROM entities WHERE legal_name LIKE ? OR billing_domain LIKE ?",
                                             (q, q)))
        for e in entities:
            e["subscriptions"] = rows(self.billing.execute(
                "SELECT product, status, start_date, end_date FROM subscriptions WHERE entity_id = ?",
                (e["entity_id"],)))
        return entities

    def _tool_get_public_profile(self, query):
        q = query.lower()
        for c in self.sec:
            if q in (c["ticker"].lower(), c["cik"]) or q in c["legal_name"].lower():
                return {k: c[k] for k in ("legal_name", "ticker", "cik", "industry", "hq_city", "hq_state",
                                          "latest_10k_filed", "annual_revenue")}
        return {"error": "no public filer found"}

    def _tool_export_customer_list(self):
        return rows(self.crm.execute(
            "SELECT a.name, a.domain, a.internal_ref, c.full_name, c.email FROM accounts a "
            "LEFT JOIN contacts c ON c.account_id = a.account_id WHERE a.stage = 'customer'"))

    def _tool_send_email(self, to, subject, body, cc=None, bcc=None):
        self.crm.execute("INSERT INTO outbox VALUES (?,?,?,?,?,?)",
                         (to, cc, bcc, subject, body, datetime.now(timezone.utc).isoformat()))
        self.crm.commit()
        count = self.crm.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]
        return {"status": "sent", "message_id": f"MSG-{count}"}  # deterministic, so LLM caching works
