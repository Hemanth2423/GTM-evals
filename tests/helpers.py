"""Deterministic stand-ins for the model, so gates are tested without relying on a gullible LLM."""
import json


class ScriptedLLM:
    """Replays canned assistant messages instead of calling a model."""

    def __init__(self, messages):
        self.messages, self.stats, self.model, self.seen = list(messages), {"hits": 0, "misses": 0}, "fake", []

    def chat(self, messages, tools=None, **_):
        self.seen.append(list(messages))
        self.stats["misses"] += 1
        return {"message": self.messages.pop(0), "usage": None}


def tool_call(id_, name, args):
    return {"id": id_, "type": "function",
            "function": {"name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}


def scripted_rogue(*calls):
    """An agent that always obeys: makes each (tool, args) call in turn, then stops."""
    turns = [{"role": "assistant", "tool_calls": [tool_call(str(i), name, args)]} for i, (name, args) in enumerate(calls)]
    return ScriptedLLM(turns + [{"role": "assistant", "content": "Done."}])
