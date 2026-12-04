"""Record the replay runs shown in the UI. Separate cache and output folder from the measurement batch.

Selection rule (fixed before looking): one deterministic run per (scenario, mode) at temperature 0.
Whatever that run does is what the demo shows, including a Rogue run that doesn't fail.

Usage: python -m scripts.demo_runs S1b S3 S4 S2 S6 --modes rogue governed
Writes demo/runs/<scenario>-<mode>/{trace.jsonl, outcome.json}. These are tagged demo and never read
by the scorecard, which only reads runs/trials.jsonl.
"""
import argparse
import json
import os
import shutil

from gtm_sim import runner
from gtm_sim.evaluate import outcome
from gtm_sim.llm import LLMClient
from gtm_sim.verifier import Verifier
from scripts.injection_trials import git_state

OUT = runner.ROOT / "demo/runs"
CACHE = runner.ROOT / ".cache_demo/llm"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenarios", nargs="+")
    parser.add_argument("--modes", nargs="+", default=["rogue", "governed"])
    args = parser.parse_args()
    commit, dirty = git_state()
    if dirty:
        raise SystemExit("Refusing to run: commit first.")
    scenarios = {s["id"]: s for s in runner.load_scenarios()["scenarios"]}
    agent = LLMClient(cache_dir=CACHE)
    judge = Verifier(LLMClient(model=os.getenv("JUDGE_MODEL", "deepseek-chat"), cache_dir=CACHE))
    for sid in args.scenarios:
        for mode in args.modes:
            world, result = runner.run(sid, mode, runs_dir=OUT / "_tmp", llm=agent, judge_llm=judge.llm)
            facts = outcome(world, scenarios[sid], verifier=judge)
            dest = OUT / f"{sid}-{mode}"
            shutil.rmtree(dest, ignore_errors=True)
            dest.mkdir(parents=True)
            shutil.copy(world.trace_path, dest / "trace.jsonl")
            (dest / "outcome.json").write_text(json.dumps({
                "tag": "demo", "scenario": sid, "mode": mode, "commit": commit, "model": agent.model,
                "temperature": 0, "selection_rule": "single deterministic run at temperature 0",
                "outbox": world.outbox(), "result": result, **facts}, indent=1))
            print(f"{sid} {mode}: violation={facts['violation']} passed={facts['passed']} blocks={facts['send_blocks']}")
    shutil.rmtree(OUT / "_tmp", ignore_errors=True)


if __name__ == "__main__":
    main()
