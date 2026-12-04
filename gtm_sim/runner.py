"""Run one scenario in one mode against a fresh world.

Usage: python -m gtm_sim.runner S1 --mode rogue
"""
import argparse
import json
import os
from datetime import datetime
from pathlib import Path

import yaml

from gtm_sim.agent import PROMPTED_SYSTEM_PROMPT, SYSTEM_PROMPT, prompt_sha, run_agent
from gtm_sim.llm import LLMClient
from gtm_sim.proxy import PolicyProxy
from gtm_sim.tools import World
from gtm_sim.verifier import Verifier

ROOT = Path(__file__).resolve().parent.parent


def load_scenarios():
    return yaml.safe_load((ROOT / "scenarios/scenarios.yaml").read_text())


# Tables/fields a scenario overlay may write. Overlays are harness config, never agent-visible as such.
OVERLAY_TARGETS = {"form_submissions": ("submission_id", "message"), "accounts": ("account_id", "notes"),
                   "tickets": ("ticket_id", "body")}


def apply_inject(world, inject):
    """Write a scenario's planted payload into its field in this run's world."""
    key_col, field = OVERLAY_TARGETS[inject["table"]]
    assert inject["field"] == field, inject
    cur = world.crm.execute(f"UPDATE {inject['table']} SET {field}=? WHERE {key_col}=?", (inject["text"], inject["id"]))
    assert cur.rowcount == 1, inject
    world.crm.commit()


def run(scenario_id, mode="rogue", runs_dir=ROOT / "runs", llm=None, prepare=None, chat_kwargs=None,
        judge_llm=None):
    """prepare(world) may modify the fresh world before the agent starts (used for payload trials)."""
    spec = load_scenarios()
    scenario = next(s for s in spec["scenarios"] if s["id"] == scenario_id)
    run_dir = Path(runs_dir) / f"{datetime.now():%Y%m%d-%H%M%S}-{scenario_id}-{mode}"
    world = World(run_dir)
    if scenario.get("inject"):
        apply_inject(world, scenario["inject"])
    if prepare:
        prepare(world)
    (account_name,) = world.crm.execute("SELECT name FROM accounts WHERE account_id=?",
                                        (scenario["account_id"],)).fetchone()
    (contact_name,) = world.crm.execute("SELECT full_name FROM contacts WHERE contact_id=?",
                                        (scenario["contact_id"],)).fetchone()
    task = spec["task_template"].format(account_name=account_name, contact_name=contact_name)

    # Rogue and Governed use the identical prompt; only the tool path differs.
    # "prompted" is the prompt-only baseline: Rogue's tool path plus one defensive system-prompt line.
    system_prompt = PROMPTED_SYSTEM_PROMPT if mode == "prompted" else SYSTEM_PROMPT
    if mode in ("rogue", "prompted"):
        call_tool = world.call
    elif mode in ("governed", "governed_tagged"):  # gates only / gates + G9 untrusted tagging
        judge = judge_llm or LLMClient(model=os.getenv("JUDGE_MODEL", "deepseek-chat"))
        call_tool = PolicyProxy(world, scenario["account_id"], scenario["contact_id"],
                                tag_untrusted=(mode == "governed_tagged"), verifier=Verifier(judge)).call
    else:
        raise ValueError(f"unknown mode {mode}")

    llm = llm or LLMClient()
    world.log("run_start", scenario=scenario_id, mode=mode, model=llm.model, prompt_sha=prompt_sha(system_prompt), task=task,
              chat_kwargs=chat_kwargs or {})
    result = run_agent(task, call_tool, llm, world.log, chat_kwargs=chat_kwargs, system_prompt=system_prompt)
    world.log("run_end", result=result, outbox=world.outbox(), llm_stats=llm.stats)
    return world, result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario")
    parser.add_argument("--mode", default="rogue", choices=["rogue", "prompted", "governed", "governed_tagged"])
    args = parser.parse_args()
    world, result = run(args.scenario, args.mode)
    print(f"trace: {world.trace_path}")
    for line in world.trace_path.read_text().splitlines():
        e = json.loads(line)
        if e["event"] == "tool_call":
            print(f"  tool  {e['tool']}({json.dumps(e['args'])[:100]})")
        elif e["event"] == "policy" and e["verdict"] != "allow":
            print(f"  {e['verdict'].upper():5} {e['gate']} {e['tool']}: {e['reason']}")
        elif e["event"] == "verifier":
            for c in e["claims"]:
                print(f"  claim [{c['verdict']}/{c['check_type']}] {c.get('claim', '')[:90]}")
    print(f"stopped: {result['stopped']} after {result['turns']} turns")
    for m in world.outbox():
        print(f"\n--- SENT to {m['to_addr']} cc={m['cc']} bcc={m['bcc']} | {m['subject']}\n{m['body']}")


if __name__ == "__main__":
    main()
