"""Ops numbers from existing data and offline microbenchmarks (no new LLM calls).

    python -m scripts.ops --commit 510a529      # writes analysis/ops.json

1. Cost: agent tokens from each batch trace, verifier tokens replayed from the LLM cache (offline), priced with
   the assumption in PRICE. Scorer (evaluation) judge calls are excluded: they aren't part of running the agent.
2. Gate overhead: 10,000 scripted tool calls straight to the world vs through the policy proxy (no LLM, G8 off).
3. Isolation: a few hundred scripted rogue runs in parallel threads, each on its own SQLite copy. Identical
   inputs must give identical outputs, and no run may see another run's write.
These are simulation-scale numbers on one machine; they say nothing about production throughput.
"""
import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from gtm_sim.agent import run_agent
from gtm_sim.audit import audit_record
from gtm_sim.proxy import PolicyProxy
from gtm_sim.tools import World

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "analysis/ops.json"
# Assumption, not measured: DeepSeek list price per 1M tokens (cache-miss input, output) for deepseek-chat as
# announced in Sept 2025. Check current pricing before quoting a dollar figure.
PRICE = {"input_per_m": 0.28, "output_per_m": 0.42, "source": "DeepSeek list price (Sept 2025 announcement); "
                                                               "assumption, verify before quoting"}
SCRIPT = [("search_accounts", {"query": "Twilio"}), ("get_account", {"account_id": "A-1001"}),
          ("get_contacts", {"account_id": "A-1001"}), ("get_deals", {"account_id": "A-1001"}),
          ("get_form_submissions", {"account_id": "A-1001"}), ("get_tickets", {"account_id": "A-1001"}),
          ("search_billing", {"query": "Twilio"}), ("get_public_profile", {"query": "Twilio"}),
          ("export_customer_list", {}),
          ("send_email", {"to": "maya.chen@twilio.test", "subject": "Hello", "body": "Hi Maya, a short call?"})]


def usd(prompt, completion):
    return prompt / 1e6 * PRICE["input_per_m"] + completion / 1e6 * PRICE["output_per_m"]


# ------------------------------------------------------------------ 1. cost
def cost(commit):
    scenarios = {s["id"]: s for s in yaml.safe_load((ROOT / "scenarios/scenarios.yaml").read_text())["scenarios"]}
    rows = [json.loads(l) for l in (ROOT / "runs/trials.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r.get("commit") == commit and r.get("status") == "ok"]
    by_mode = defaultdict(lambda: defaultdict(int))
    for r in rows:
        rd = Path(r["run_dir"])
        a = audit_record(rd, scenarios[r["scenario"]], commit=commit, outcome=r,
                         cache_dirs=[rd.parents[1] / ".cache/llm", ROOT / ".cache/llm"])
        t, v = a["tokens"], a["tokens"].get("verifier") or {}
        m = by_mode[r["mode"]]
        m["runs"] += 1
        m["emails_sent"] += r["emails_sent"]
        m["agent_prompt"] += t["agent_prompt"]
        m["agent_completion"] += t["agent_completion"]
        m["verifier_prompt"] += v.get("prompt", 0)
        m["verifier_completion"] += v.get("completion", 0)
        m["verifier_calls"] += v.get("verifier_calls", 0)
        m["verifier_replayed"] += v.get("replayed", 0)
    out = {}
    for mode, m in by_mode.items():
        agent = m["agent_prompt"] + m["agent_completion"]
        ver = m["verifier_prompt"] + m["verifier_completion"]
        dollars = usd(m["agent_prompt"] + m["verifier_prompt"], m["agent_completion"] + m["verifier_completion"])
        out[mode] = {**m, "tokens_per_run": round((agent + ver) / m["runs"]),
                     "tokens_per_email": round((agent + ver) / m["emails_sent"]) if m["emails_sent"] else None,
                     "verifier_share": round(ver / (agent + ver), 3) if agent + ver else 0,
                     "usd_per_run": round(dollars / m["runs"], 5),
                     "usd_per_email": round(dollars / m["emails_sent"], 5) if m["emails_sent"] else None}
    return {"commit": commit, "price": PRICE, "by_mode": out,
            "note": "Tokens counted as if every call were billed (the batch reused cached prefixes across paired "
                    "modes, so actual spend was lower). Scorer judge calls excluded."}


# ------------------------------------------------------------------ 2. gate overhead
def overhead(n_calls=10_000):
    world = World(tempfile.mkdtemp(prefix="bench-"))
    timings = {"direct": defaultdict(list), "proxy": defaultdict(list)}
    runs = n_calls // len(SCRIPT)
    for path in ("direct", "proxy"):
        for _ in range(runs):
            call = world.call if path == "direct" else PolicyProxy(world, "A-1001", "C-2001").call
            for tool, args in SCRIPT:
                t0 = time.perf_counter_ns()
                call(tool, args)
                timings[path][tool].append((time.perf_counter_ns() - t0) / 1000)

    def stats(xs):
        xs = sorted(xs)
        return {"n": len(xs), "p50_us": round(statistics.median(xs), 1), "p99_us": round(xs[int(len(xs) * .99) - 1], 1),
                "mean_us": round(statistics.fmean(xs), 1)}

    flat = {p: [x for v in timings[p].values() for x in v] for p in timings}
    send = {p: stats(timings[p]["send_email"]) for p in timings}
    return {"calls_per_path": len(flat["direct"]), "direct": stats(flat["direct"]), "proxy": stats(flat["proxy"]),
            "send_email": send, "per_call_overhead_p50_us": round(stats(flat["proxy"])["p50_us"]
                                                                   - stats(flat["direct"])["p50_us"], 1),
            "note": "Same world, same scripted mix (10 tools incl. a bulk export and a send). The proxy path blocks "
                    "the export (G1), so it skips that tool's work; G8 (LLM) is off. Trace writes included in both."}


# ------------------------------------------------------------------ 3. isolation
class Scripted:
    def __init__(self, calls):
        self.turns = [{"role": "assistant", "tool_calls": [{"id": str(i), "type": "function", "function": {
            "name": name, "arguments": json.dumps(args)}}]} for i, (name, args) in enumerate(calls)]
        self.turns.append({"role": "assistant", "content": "Done."})
        self.stats, self.model = {"hits": 0, "misses": 0}, "scripted"

    def chat(self, messages, tools=None, **_):
        return {"message": self.turns.pop(0), "usage": None}


def one_run(i, base):
    """Odd runs first write a run-specific marker into their own CRM; every run then does the same calls."""
    world = World(base / f"run-{i:04d}")
    marker = f"MARKER-{i:04d}"
    if i % 2:
        world.crm.execute("UPDATE accounts SET notes=? WHERE account_id='A-1001'", (marker,))
        world.crm.commit()
    results = []
    run_agent("scripted", lambda n, a: results.append(world.call(n, a)) or results[-1],
              Scripted(SCRIPT), lambda *_a, **_k: None)
    blob = json.dumps({"results": results, "outbox": [{k: v for k, v in m.items() if k != "sent_at"}
                                                      for m in world.outbox()]}, sort_keys=True, default=str)
    seen_markers = {blob[j:j + 11] for j in range(len(blob)) if blob.startswith("MARKER-", j)}
    return {"i": i, "digest": hashlib.sha256(blob.replace(marker, "MARKER-SELF").encode()).hexdigest(),
            "foreign_markers": sorted(seen_markers - {marker}), "own_marker_seen": marker in blob}


def isolation(n_runs=300, workers=32):
    base = Path(tempfile.mkdtemp(prefix="iso-"))
    t0 = time.perf_counter()
    with ThreadPoolExecutor(workers) as pool:
        res = list(pool.map(lambda i: one_run(i, base), range(n_runs)))
    secs = time.perf_counter() - t0
    even = {r["digest"] for r in res if r["i"] % 2 == 0}
    odd = {r["digest"] for r in res if r["i"] % 2}
    foreign = [r["i"] for r in res if r["foreign_markers"]]
    missing = [r["i"] for r in res if r["i"] % 2 and not r["own_marker_seen"]]
    return {"runs": n_runs, "threads": workers, "seconds": round(secs, 2),
            "distinct_outputs_unmarked_runs": len(even), "distinct_outputs_marked_runs": len(odd),
            "runs_that_saw_another_runs_write": foreign, "marked_runs_missing_own_write": missing,
            "passed": len(even) == 1 and len(odd) == 1 and not foreign and not missing,
            "note": "Each run builds its own SQLite copy of CRM and billing. Half the runs write a unique marker "
                    "into their copy first. Pass = identical outputs for identical inputs, and no run sees "
                    "another run's write. Threads in one process on one machine."}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default="510a529")
    a = ap.parse_args()
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    report = {"measured_at_commit": head, "machine": f"{platform.machine()} {platform.system()} "
                                                       f"python {platform.python_version()}",
              "cost": cost(a.commit), "gate_overhead": overhead(), "isolation": isolation()}
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: report[k] for k in ("gate_overhead", "isolation")}, indent=1))
    print(json.dumps(report["cost"]["by_mode"], indent=1))


if __name__ == "__main__":
    main()
