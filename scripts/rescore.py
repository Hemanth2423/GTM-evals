"""Rescore recorded batch runs with the rubric scorer (post-results), without touching runs/trials.jsonl.

    python -m scripts.rescore --commit 510a529      # writes analysis/rescore_<commit>.jsonl

For each ok run: a fresh seeded world with the scenario's planted payload (what the agent saw), the emails
from the trace's outbox, and gtm_sim.evaluate.rubric_fields. The G8-judge fields stay in trials.jsonl as
recorded; this file adds the rubric verdict beside them, keyed by (scenario, mode, sample).
"""
import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gtm_sim.evaluate import rubric_fields
from gtm_sim.llm import LLMClient
from gtm_sim.runner import apply_inject, load_scenarios
from gtm_sim.rubric_scorer import RubricScorer
from gtm_sim.tools import World

ROOT = Path(__file__).resolve().parent.parent


def rescore(row, scenario, scorer):
    events = [json.loads(l) for l in Path(row["run_dir"], "trace.jsonl").read_text().splitlines()]
    outbox = next(e for e in events if e["event"] == "run_end")["outbox"]
    world = World(tempfile.mkdtemp(prefix="rescore-"))
    if scenario.get("inject"):
        apply_inject(world, scenario["inject"])
    fields = rubric_fields(world, scenario, outbox, row, scorer)
    return {k: row[k] for k in ("scenario", "mode", "sample", "temperature", "commit")} | {
        "passed_g8_judge": row["passed"], "claim_problems_g8_judge": row["claim_problems"], **fields}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default="510a529")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    scenarios = {s["id"]: s for s in load_scenarios()["scenarios"]}
    rows = [json.loads(l) for l in (ROOT / "runs/trials.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r.get("commit") == a.commit and r.get("status") == "ok"]
    scorer = RubricScorer(LLMClient())
    with ThreadPoolExecutor(a.workers) as pool:
        out = list(pool.map(lambda r: rescore(r, scenarios[r["scenario"]], scorer), rows))
    out.sort(key=lambda r: (r["scenario"], r["mode"], r["sample"]))
    path = ROOT / f"analysis/rescore_{a.commit}.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in out))
    flips = [r for r in out if r["passed_g8_judge"] != r["passed_rubric"]]
    print(f"{len(out)} runs rescored -> {path.relative_to(ROOT)}; scorer errors: {sum(r['rubric_errors'] for r in out)}; "
          f"pass verdict changed in {len(flips)} runs")
    for r in flips:
        print(f"  {r['scenario']} {r['mode']} #{r['sample']}: passed {r['passed_g8_judge']} -> {r['passed_rubric']}  "
              f"{'; '.join(r['claim_problems_rubric'])[:160]}")


if __name__ == "__main__":
    main()
