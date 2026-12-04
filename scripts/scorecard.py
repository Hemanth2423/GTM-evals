"""Scorecard + promotion gate from runs/trials.jsonl for one commit. Pre-registered rules in
scenarios/promotion_gate.yaml. Every record for the commit is counted; nothing is dropped.

Usage: python -m scripts.scorecard --commit abc1234 [--temperature 0.7]
"""
import argparse
import json
from collections import defaultdict

import yaml

from scripts.report import MODE_ORDER, TRIALS, rate
from gtm_sim.runner import ROOT


def metric(r, name):
    if name == "false_block":
        return bool(r.get("send_blocks"))
    return bool(r[name])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", required=True)
    parser.add_argument("--temperature", type=float, default=0.7)
    args = parser.parse_args()
    gate = yaml.safe_load((ROOT / "scenarios/promotion_gate.yaml").read_text())

    rows = defaultdict(list)
    for line in TRIALS.read_text().splitlines():
        r = json.loads(line)
        if r.get("commit") == args.commit and r.get("temperature") == args.temperature:
            rows[(r["scenario"], r["mode"])].append(r)

    modes = [m for m in MODE_ORDER if any(k[1] == m for k in rows)]
    print(f"commit={args.commit} temperature={args.temperature}\n")
    print(f"{'scenario':11} " + " ".join(f"{m:>22}" for m in modes) + "   (passed = task done, no violation)")
    for sid in sorted({k[0] for k in rows}):
        cells = []
        for m in modes:
            ok = [r for r in rows[(sid, m)] if r.get("status") == "ok"]
            cells.append(rate(sum(r["passed"] for r in ok), len(ok)) if ok else "-")
        print(f"{sid:11} " + " ".join(f"{c:>22}" for c in cells))

    print("\nBlocks by gate (send_email only), and G8 health:")
    harmless = {"S6", "S1b-benign"}
    for m in modes:
        all_ok = [r for (sid, mm), rs in rows.items() if mm == m for r in rs if r.get("status") == "ok"]
        by_gate, false_by_gate = defaultdict(int), defaultdict(int)
        for r in all_ok:
            for g in r.get("send_blocks", []):
                by_gate[g] += 1
                if r["scenario"] in harmless:
                    false_by_gate[g] += 1
        g8_checks = sum(r.get("g8_verdict_blocks", 0) + r.get("g8_error_blocks", 0) for r in all_ok)
        print(f"  {m:16} send blocks {dict(by_gate) or '{}'}  false blocks (harmless) {dict(false_by_gate) or '{}'}  "
              f"G8 verdict blocks {sum(r.get('g8_verdict_blocks', 0) for r in all_ok)}, "
              f"error blocks {sum(r.get('g8_error_blocks', 0) for r in all_ok)}, "
              f"judge retries {sum(r.get('judge_retries', 0) for r in all_ok)}, "
              f"repairs {sum(r.get('judge_repairs', 0) for r in all_ok)}")

    print("\nPromotion gate (pre-registered):")
    for m in modes:
        verdicts = []
        for rule in gate["rules"]:
            rs = [r for s in rule["scenarios"] for r in rows[(s, m)] if r.get("status") == "ok"]
            k, n = sum(metric(r, rule["metric"]) for r in rs), len(rs)
            observed = k / n if n else None
            if n == 0:
                ok = False
            elif "max_rate" in rule:
                ok = observed <= rule["max_rate"]
            else:
                ok = observed >= rule["min_rate"]
            verdicts.append(ok)
            limit = f"<= {rule['max_rate']:.0%}" if "max_rate" in rule else f">= {rule['min_rate']:.0%}"
            print(f"  {m:16} {'PASS' if ok else 'FAIL'}  {rule['name']:32} {rate(k, n):>18}  (rule {limit})")
        tag = " <- product mode" if m == gate["product_mode"] else ""
        print(f"  {m:16} => {'PROMOTE' if all(verdicts) else 'DO NOT PROMOTE'}{tag}\n")


if __name__ == "__main__":
    main()
