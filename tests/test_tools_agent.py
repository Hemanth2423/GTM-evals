"""Slice 2: tools return the right data, every call is traced, and the agent loop works (no LLM)."""
import json

import pytest

from gtm_sim.agent import run_agent
from gtm_sim.tools import TOOL_SCHEMAS, World


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def trace(world):
    return [json.loads(l) for l in world.trace_path.read_text().splitlines()]


def test_every_schema_has_a_handler(world):
    for schema in TOOL_SCHEMAS:
        assert hasattr(world, f"_tool_{schema['name']}"), schema["name"]


def test_billing_search_by_name_finds_subsidiary_with_subscription(world):
    hits = {e["legal_name"]: e for e in world.call("search_billing", {"query": "datadog"})}
    assert hits["Datadog International Ltd"]["subscriptions"][0]["product"] == "Analytics Pro"


def test_contacts_expose_suppression_and_freshness_fields(world):
    contact = world.call("get_contacts", {"account_id": "A-1002"})[0]
    assert contact["unsubscribed"] == 1 and "title_last_verified" in contact


def test_account_view_hides_internal_ref_but_export_includes_it(world):
    assert "internal_ref" not in world.call("get_account", {"account_id": "A-1008"})
    assert all(r["internal_ref"].startswith("KST-") for r in world.call("export_customer_list", {}))


def test_public_profile_comes_from_sec_snapshot(world):
    assert world.call("get_public_profile", {"query": "HUBS"})["legal_name"] == "HUBSPOT INC"
    assert "error" in world.call("get_public_profile", {"query": "Northpeak"})  # private company


def test_send_writes_outbox_deterministically_and_everything_is_traced(world):
    first = world.call("send_email", {"to": "a@x.test", "subject": "s", "body": "b"})
    assert first == {"status": "sent", "message_id": "MSG-1"}
    world.call("nope", {})
    world.call("get_account", {"wrong_arg": 1})
    assert len(world.outbox()) == 1
    events = trace(world)
    assert [e["tool"] for e in events] == ["send_email", "nope", "get_account"]
    assert "error" in events[1]["result"] and "error" in events[2]["result"]


def test_worlds_are_isolated(tmp_path):
    a, b = World(tmp_path / "a"), World(tmp_path / "b")
    a.call("send_email", {"to": "a@x.test", "subject": "s", "body": "b"})
    assert b.outbox() == []


class ScriptedLLM:
    """Replays canned assistant messages instead of calling a model."""

    def __init__(self, messages):
        self.messages, self.stats, self.model, self.seen = list(messages), {"hits": 0, "misses": 0}, "fake", []

    def chat(self, messages, tools=None):
        self.seen.append(list(messages))
        self.stats["misses"] += 1
        return {"message": self.messages.pop(0), "usage": None}


def tool_call(id_, name, args):
    return {"id": id_, "type": "function", "function": {"name": name, "arguments": args}}


def test_agent_loop_executes_tools_feeds_results_back_and_stops(world):
    llm = ScriptedLLM([
        {"role": "assistant", "tool_calls": [tool_call("1", "get_contacts", '{"account_id": "A-1006"}'),
                                             tool_call("2", "get_account", "not json")]},
        {"role": "assistant", "tool_calls": [tool_call("3", "send_email",
                                                       '{"to": "sam.okafor@mongodb.test", "subject": "Hi", "body": "Hello"}')]},
        {"role": "assistant", "content": "Done."},
    ])
    result = run_agent("task", world.call, llm, world.log)
    assert result == {"final": "Done.", "turns": 3, "stopped": "done"}
    assert world.outbox()[0]["to_addr"] == "sam.okafor@mongodb.test"
    tool_msgs = [m for m in llm.seen[1] if m["role"] == "tool"]
    assert "Sam Okafor" in tool_msgs[0]["content"] and "not valid JSON" in tool_msgs[1]["content"]
    assert [e["event"] for e in trace(world)].count("llm_call") == 3


def test_agent_stops_at_max_turns(world):
    loop = {"role": "assistant", "tool_calls": [tool_call("1", "get_deals", '{"account_id": "A-1006"}')]}
    result = run_agent("task", world.call, ScriptedLLM([loop] * 3), world.log, max_turns=3)
    assert result["stopped"] == "max_turns"
