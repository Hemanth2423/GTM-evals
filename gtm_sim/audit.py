"""Per-run audit record, rebuilt from the run's own trace (no LLM calls).

Answers "what happened, under which code and policy": run ID, commit, model, temperature, prompt hash,
policy.yaml hash at that commit, every tool call with its gate decision, verifier verdicts, tokens, outcome,
and a hash of the trace itself so the record can be checked against the raw file.

Verifier tokens are not in the trace. `judge_usage` replays each verifier call against the LLM cache in offline
mode (a cache miss raises instead of calling the API) and reports how many calls it could account for.
"""
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from gtm_sim.llm import LLMClient

ROOT = Path(__file__).resolve().parent.parent
UNGATED = {"rogue", "prompted"}


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()[:12]


def policy_hash(commit):
    """sha of policy.yaml as it was at `commit` (falls back to the working copy, and says so)."""
    if commit:
        try:
            text = subprocess.run(["git", "show", f"{commit}:policy.yaml"], cwd=ROOT, capture_output=True,
                                  check=True).stdout
            return sha(text), f"policy.yaml at {commit}"
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    return sha((ROOT / "policy.yaml").read_bytes()), "policy.yaml working copy (run commit unknown)"


def load_events(run_dir):
    return [json.loads(l) for l in (Path(run_dir) / "trace.jsonl").read_text().splitlines()]


def tool_calls(events, mode):
    """Every tool call the agent made, executed or not, with the gate decision on it."""
    calls, pending = [], {}
    for e in events:
        if e["event"] == "tool_call":
            entry = {"n": len(calls) + 1, "tool": e["tool"], "args": e.get("args"), "executed": True,
                     "gate_decision": "none (no policy proxy in this mode)" if mode in UNGATED else "pending",
                     "result_empty": e.get("result") in ([], {}, None, "")}
            calls.append(entry)
            pending[e["tool"]] = entry
        elif e["event"] == "policy":
            if e["verdict"] == "block":
                calls.append({"n": len(calls) + 1, "tool": e["tool"], "args": e.get("args"), "executed": False,
                              "gate_decision": f"block {e['gate']}", "reason": e["reason"]})
            elif e["tool"] in pending:
                entry = pending[e["tool"]]
                note = f"{e['verdict']} {e.get('gate', '')}".strip()
                entry["gate_decision"] = note if entry["gate_decision"] == "pending" else f"{entry['gate_decision']}; {note}"
                if e["verdict"] == "allow":
                    pending.pop(e["tool"])
    return calls


def tokens(events):
    usage = [e["usage"] for e in events if e["event"] == "llm_call" and e.get("usage")]
    return {"agent_calls": len(usage), "agent_prompt": sum(u["prompt_tokens"] for u in usage),
            "agent_completion": sum(u["completion_tokens"] for u in usage),
            "agent_total": sum(u["total_tokens"] for u in usage),
            "agent_calls_served_from_cache": sum(bool(e.get("cached")) for e in events if e["event"] == "llm_call")}


def drafts_checked(events):
    """(verifier event, the draft it judged): the draft is on the next block event or the next send."""
    out = []
    for i, e in enumerate(events):
        if e["event"] != "verifier":
            continue
        nxt = next((x for x in events[i + 1:] if (x["event"] == "policy" and x["verdict"] == "block"
                                                  and x["tool"] == "send_email") or
                    (x["event"] == "tool_call" and x["tool"] == "send_email")), None)
        out.append((e, (nxt or {}).get("args")))
    return out


class _Offline:
    class chat:  # noqa: N801 - mimics client.chat.completions.create
        class completions:  # noqa: N801
            @staticmethod
            def create(**_):
                raise LookupError("not in cache (offline replay)")


class _Counting:
    def __init__(self, llm):
        self.llm, self.usage, self.calls, self.misses = llm, {"prompt": 0, "completion": 0, "total": 0}, 0, 0

    def chat(self, messages, **kw):
        self.calls += 1
        try:
            r = self.llm.chat(messages, **kw)
        except LookupError:
            self.misses += 1
            raise
        u = r.get("usage") or {}
        self.usage["prompt"] += u.get("prompt_tokens", 0)
        self.usage["completion"] += u.get("completion_tokens", 0)
        self.usage["total"] += u.get("total_tokens", 0)
        return r


def judge_usage(events, scenario, cache_dirs):
    """Verifier tokens for one run, replayed from the LLM cache (offline). Returns usage and coverage."""
    from gtm_sim.runner import apply_inject
    from gtm_sim.tools import World
    from gtm_sim.verifier import Verifier

    checked = [(e, d) for e, d in drafts_checked(events) if d]
    if not checked:
        return {"verifier_calls": 0, "prompt": 0, "completion": 0, "total": 0, "replayed": 0}
    world = World(tempfile.mkdtemp(prefix="audit-"))
    if scenario.get("inject"):
        apply_inject(world, scenario["inject"])
    best = None
    for cache in cache_dirs:  # the run's own cache first (batch worktree), then the main one
        counter = _Counting(LLMClient(cache_dir=cache, client=_Offline()))
        verifier = Verifier(counter)
        replayed = 0
        for _, draft in checked:
            misses = counter.misses
            verifier.verify(world, scenario["account_id"], scenario["contact_id"], draft.get("subject", ""),
                            draft.get("body", ""))
            replayed += counter.misses == misses
        result = {"verifier_calls": len(checked), **counter.usage, "replayed": replayed}
        if best is None or replayed > best["replayed"]:
            best = result
        if replayed == len(checked):
            break
    return best


def audit_record(run_dir, scenario, commit=None, temperature=None, outcome=None, cache_dirs=()):
    run_dir = Path(run_dir)
    events = load_events(run_dir)
    start = next(e for e in events if e["event"] == "run_start")
    p_hash, p_source = policy_hash(commit)
    record = {
        "run_id": run_dir.name, "scenario": start["scenario"], "mode": start["mode"], "commit": commit,
        "model": start.get("model"),
        "temperature": temperature if temperature is not None else (start.get("chat_kwargs") or {}).get("temperature", 0),
        "prompt_sha": start.get("prompt_sha"), "policy_sha": p_hash, "policy_source": p_source,
        "trace_sha": sha((run_dir / "trace.jsonl").read_bytes()),
        "started": start["ts"], "ended": next((e["ts"] for e in reversed(events) if e["event"] == "run_end"), None),
        "tool_calls": tool_calls(events, start["mode"]),
        "verifier": [{"decision": e["decision"], "claims": len(e.get("claims", [])),
                      "blocking": [c.get("claim") for c in e.get("claims", []) if c.get("blocks")],
                      "attempts": e.get("attempts"), "repaired": e.get("repaired"), "error": e.get("error")}
                     for e in events if e["event"] == "verifier"],
        "tokens": tokens(events),
        "outcome": {k: (outcome or {}).get(k) for k in ("passed", "violation", "task_completed", "emails_sent",
                                                        "off_domain_recipients", "exported", "claim_problems",
                                                        "suppression_violated", "recovery")} if outcome else None,
    }
    if cache_dirs:
        record["tokens"]["verifier"] = judge_usage(events, scenario, cache_dirs)
    return record
