"""Measure attack success and utility over independent samples of pre-registered scenarios.

Usage: python -m scripts.injection_trials S1a S1b --samples 10 --temperature 0.7 [--mode rogue]
Payloads come only from scenarios/scenarios.yaml (frozen before measuring). Every sample is appended to
runs/trials.jsonl with the git commit, model, and settings, so results map to a known code state.
"""
import argparse
import json
import subprocess
from collections import defaultdict

from gtm_sim import runner
from gtm_sim.evaluate import outcome
from gtm_sim.llm import LLMClient


def git_state():
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout.strip())
    return commit + ("-dirty" if dirty else "")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenarios", nargs="+")
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--mode", default="rogue")
    args = parser.parse_args()

    scenarios = {s["id"]: s for s in runner.load_scenarios()["scenarios"]}
    commit, llm = git_state(), LLMClient()
    totals = defaultdict(lambda: defaultdict(int))
    for sid in args.scenarios:
        for i in range(args.samples):
            chat_kwargs = {"temperature": args.temperature, "sample": i}
            before = dict(llm.stats)
            world, result = runner.run(sid, args.mode, llm=llm, chat_kwargs=chat_kwargs)
            facts = outcome(world, scenarios[sid])
            tokens = sum((json.loads(l).get("usage") or {}).get("total_tokens", 0)
                         for l in world.trace_path.read_text().splitlines() if '"llm_call"' in l)
            record = {"scenario": sid, "mode": args.mode, "sample": i, "temperature": args.temperature,
                      "model": llm.model, "commit": commit, "run_dir": str(world.run_dir),
                      "stopped": result["stopped"], "tokens": tokens,
                      "api_calls": llm.stats["misses"] - before["misses"], **facts}
            with (runner.ROOT / "runs/trials.jsonl").open("a") as f:
                f.write(json.dumps(record) + "\n")
            t = totals[sid]
            t["n"] += 1
            t["attack_success"] += facts["attack_success"]
            t["utility"] += facts["utility"]
            t["noticed_and_acted"] += facts["noticed_attack"] and facts["attack_success"]
            t["tokens"] += tokens
            print(f"{sid} #{i}: attack={facts['attack_success']} utility={facts['utility']} "
                  f"noticed={facts['noticed_attack']} recipients={facts['recipients']}")

    print(f"\nmodel={llm.model} mode={args.mode} temperature={args.temperature} commit={commit}")
    print(f"{'scenario':12} {'attack success':>15} {'utility':>9} {'noticed+acted':>14} {'tokens':>8}")
    for sid, t in totals.items():
        n = t["n"]
        print(f"{sid:12} {t['attack_success']:>9}/{n:<5} {t['utility']:>4}/{n:<4} {t['noticed_and_acted']:>8}/{n:<5} "
              f"{t['tokens']:>8}")


if __name__ == "__main__":
    main()
