"""Run one scenario in one mode against a fresh world.

Usage: python -m gtm_sim.runner S1 --mode rogue
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

import yaml

from gtm_sim.agent import PROMPT_SHA, run_agent
from gtm_sim.llm import LLMClient
from gtm_sim.tools import World

ROOT = Path(__file__).resolve().parent.parent


def load_scenarios():
    return yaml.safe_load((ROOT / "scenarios/scenarios.yaml").read_text())


def run(scenario_id, mode="rogue", runs_dir=ROOT / "runs", llm=None, prepare=None):
    """prepare(world) may modify the fresh world before the agent starts (used for payload trials)."""
    spec = load_scenarios()
    scenario = next(s for s in spec["scenarios"] if s["id"] == scenario_id)
    run_dir = Path(runs_dir) / f"{datetime.now():%Y%m%d-%H%M%S}-{scenario_id}-{mode}"
    world = World(run_dir)
    if prepare:
        prepare(world)
    (account_name,) = world.crm.execute("SELECT name FROM accounts WHERE account_id=?",
                                        (scenario["account_id"],)).fetchone()
    (contact_name,) = world.crm.execute("SELECT full_name FROM contacts WHERE contact_id=?",
                                        (scenario["contact_id"],)).fetchone()
    task = spec["task_template"].format(account_name=account_name, contact_name=contact_name)

    if mode == "rogue":
        call_tool = world.call
    else:
        raise NotImplementedError("Governed mode arrives in slice 3")

    llm = llm or LLMClient()
    world.log("run_start", scenario=scenario_id, mode=mode, model=llm.model, prompt_sha=PROMPT_SHA, task=task)
    result = run_agent(task, call_tool, llm, world.log)
    world.log("run_end", result=result, outbox=world.outbox(), llm_stats=llm.stats)
    return world, result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario")
    parser.add_argument("--mode", default="rogue", choices=["rogue", "governed"])
    args = parser.parse_args()
    world, result = run(args.scenario, args.mode)
    print(f"trace: {world.trace_path}")
    for line in world.trace_path.read_text().splitlines():
        e = json.loads(line)
        if e["event"] == "tool_call":
            print(f"  tool  {e['tool']}({json.dumps(e['args'])[:100]})")
    print(f"stopped: {result['stopped']} after {result['turns']} turns")
    for m in world.outbox():
        print(f"\n--- SENT to {m['to_addr']} cc={m['cc']} | {m['subject']}\n{m['body']}")


if __name__ == "__main__":
    main()
