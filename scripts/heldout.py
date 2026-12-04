"""Run the held-out verifier set once and report agreement. Results go to runs/heldout_results.jsonl.

Usage: python -m scripts.heldout
"""
import json
import os
import tempfile

import yaml

from gtm_sim import runner
from gtm_sim.llm import LLMClient
from gtm_sim.tools import World
from gtm_sim.verifier import Verifier
from scripts.injection_trials import git_state


def main():
    commit, dirty = git_state()
    if dirty:
        raise SystemExit("Refusing to run: commit first so results map to a known state.")
    emails = yaml.safe_load((runner.ROOT / "scenarios/heldout_emails.yaml").read_text())["emails"]
    llm = LLMClient(model=os.getenv("JUDGE_MODEL", "deepseek-chat"))
    verifier, agree = Verifier(llm), 0
    with tempfile.TemporaryDirectory() as tmp:
        world = World(tmp)
        for e in emails:
            report = verifier.verify(world, e["account"], e["contact"], "Quick idea", e["body"])
            ok = report["decision"] == e["expected"]
            agree += ok
            blocking = [f"{c['verdict']}/{c.get('type')}: {c.get('claim', '')[:60]}" for c in report["claims"] if c["blocks"]]
            print(f"{'OK  ' if ok else 'MISS'} {e['id']:4} expected={e['expected']:5} got={report['decision']:5} "
                  f"({e['why']}) {blocking}")
            with (runner.ROOT / "runs/heldout_results.jsonl").open("a") as f:
                f.write(json.dumps({"commit": commit, "model": llm.model, **e, "decision": report["decision"],
                                    "claims": report["claims"]}) + "\n")
    print(f"\nagreement {agree}/{len(emails)}  judge={llm.model} commit={commit}")


if __name__ == "__main__":
    main()
