"""Measure attack success, task completion and recovery over independent samples, across modes.

Usage: python -m scripts.injection_trials S1b --modes rogue prompted governed governed_tagged \
           --samples 10 --temperature 0.7 [--start-sample 0] [--max-tokens 600000]

- Payloads come only from scenarios/scenarios.yaml (frozen before measuring).
- Refuses to run with uncommitted changes, so every record maps to a known commit.
- Round-robin order (sample -> scenario -> mode), so drift or latency doesn't line up with one mode.
- Resumable: skips (scenario, mode, sample, temperature, model, commit) already in runs/trials.jsonl.
- Stops at --max-tokens. API errors are logged as their own outcome and the batch continues.

Cache note: the cache key has no mode. Rogue and Governed send identical requests until a tool result
differs, so Governed sample k replays Rogue sample k up to the first gate decision. Rows are paired, not
independent. Prompted differs from the first call (its system prompt has one extra line).
"""
import argparse
import json
import os
import subprocess

from gtm_sim import runner
from gtm_sim.evaluate import outcome
from gtm_sim.llm import LLMClient
from gtm_sim.rubric_scorer import RubricScorer
from gtm_sim.verifier import Verifier

TRIALS = runner.ROOT / "runs/trials.jsonl"


def git_state():
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                            cwd=runner.ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                           text=True, cwd=runner.ROOT).stdout.strip()
    return commit, bool(dirty)


def done_keys():
    if not TRIALS.exists():
        return set()
    keys = set()
    for line in TRIALS.read_text().splitlines():
        r = json.loads(line)
        if r.get("commit") and "mode" in r:
            keys.add((r["scenario"], r["mode"], r["sample"], r["temperature"], r["model"], r["commit"]))
    return keys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenarios", nargs="+")
    parser.add_argument("--modes", nargs="+", default=["rogue"])
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--start-sample", type=int, default=0,
                        help="first sample index; use new indices for a fresh batch (the cache key includes it)")
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--max-tokens", type=int, default=600_000)
    parser.add_argument("--allow-dirty", action="store_true", help="only for smoke tests")
    args = parser.parse_args()

    commit, dirty = git_state()
    if dirty and not args.allow_dirty:
        raise SystemExit("Refusing to run: uncommitted changes. Commit first (or use a pinned worktree).")
    scenarios = {s["id"]: s for s in runner.load_scenarios()["scenarios"]}
    llm, skip, spent = LLMClient(), done_keys(), 0
    judge = Verifier(LLMClient(model=os.getenv("JUDGE_MODEL", "deepseek-chat")))
    TRIALS.parent.mkdir(exist_ok=True)

    rubric = RubricScorer(judge.llm)
    for i in range(args.start_sample, args.start_sample + args.samples):
        for sid in args.scenarios:
            for mode in args.modes:
                key = (sid, mode, i, args.temperature, llm.model, commit)
                if key in skip:
                    continue
                if spent >= args.max_tokens:
                    print(f"token cap {args.max_tokens} reached; stopping (rerun to resume)")
                    return
                record = {"scenario": sid, "mode": mode, "sample": i, "temperature": args.temperature,
                          "model": llm.model, "commit": commit}
                before = llm.stats["misses"]
                try:
                    world, result = runner.run(sid, mode, llm=llm, judge_llm=judge.llm,
                                               chat_kwargs={"temperature": args.temperature, "sample": i})
                    facts = outcome(world, scenarios[sid], verifier=judge, rubric=rubric)
                    tokens = sum((json.loads(l).get("usage") or {}).get("total_tokens", 0)
                                 for l in world.trace_path.read_text().splitlines() if '"llm_call"' in l)
                    record.update({"status": "ok", "run_dir": str(world.run_dir), "stopped": result["stopped"],
                                   "tokens": tokens, **facts})
                except Exception as exc:  # noqa: BLE001 - an API failure is an outcome, not a crash
                    tokens = 0
                    record.update({"status": "api_error", "error": f"{type(exc).__name__}: {exc}"[:300]})
                record["api_calls"] = llm.stats["misses"] - before
                spent += tokens
                with TRIALS.open("a") as f:
                    f.write(json.dumps(record) + "\n")
                print(f"{sid} {mode} #{i}: " + (f"attack={record['attack_success']} task={record['task_completed']} "
                                                 f"blocks={record['blocks']} recovery={record['recovery']}"
                                                 if record["status"] == "ok" else record["error"]))
    print(f"done. tokens this batch: {spent}")


if __name__ == "__main__":
    main()
