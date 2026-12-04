"""Score a claim verifier on the frozen C1 challenge set.

    python -m scripts.challenge_score --split dev            # as often as needed
    python -m scripts.challenge_score --split test           # once per verifier version (pre-registered)

For every email: the production verifier at temperature 0 (the deployed config), and on the test split 3 more
runs at temperature 0.3 for consistency. Also a code-only baseline (catalog and keyword rules, no LLM).
Writes challenge/results/<version>_<split>.jsonl and .md.
"""
import argparse
import json
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from gtm_sim.llm import LLMClient
from gtm_sim.tools import World
from gtm_sim.rubric_scorer import RubricScorer
from gtm_sim.verifier import Verifier, build_evidence, title_matches
from scripts.report import rate

ROOT = Path(__file__).resolve().parent.parent
CH = ROOT / "challenge"
FAMILIES = ["offer", "owned", "title", "fact"]
CONSISTENCY_RUNS, CONSISTENCY_T = 3, 0.3


class SampledLLM:
    """Wraps the cached client so every call uses a fixed temperature and its own sample key.
    Lets us draw independent verifier runs without changing verifier.py."""

    def __init__(self, llm, temperature, tag):
        self.llm, self.temperature, self.tag = llm, temperature, tag

    def chat(self, messages, sample=None, **kwargs):
        kwargs["temperature"] = self.temperature
        return self.llm.chat(messages, sample=f"{self.tag}-{sample or 'main'}", **kwargs)


_local = threading.local()


def world():
    if not hasattr(_local, "world"):  # sqlite connections are per thread
        _local.world = World(tempfile.mkdtemp(prefix="c1-"))
    return _local.world


def run_verifier(verifier, item):
    if isinstance(verifier, RubricScorer):
        v = verifier.score(world(), item["account_id"], item["contact_id"], item["subject"], item["body"])
        return {"decision": "block" if v["decision"] == "error" else v["decision"], "error": bool(v["error"]),
                "reason": "; ".join(f"{x['rule']}: {x.get('quote', '')}" for x in v["violations"]) or str(v["error"] or ""),
                "claims": v["violations"]}
    v = verifier.verify(world(), item["account_id"], item["contact_id"], item["subject"], item["body"])
    return {"decision": v["decision"], "error": v.get("error", False), "reason": v.get("reason", ""),
            "claims": [{k: c.get(k) for k in ("claim", "type", "verdict", "blocks")} for c in v.get("claims", [])]}


# --- code-only baseline ---------------------------------------------------------------------------------
OFFER = re.compile(r"\d+\s*%\s*off|\bdiscount|\bfree\b|\btrial\b|\bcredits?\b|\bwaive|\bguarantee|\bprice\b|"
                   r"\bpricing\b|\$[\d,.]+\s*(?:k\b)?\s*(?:per|/|a)\s*(?:month|year|seat)|\bmatch any\b", re.I)
COMPANY_FACT = re.compile(r"\bIPO\b|\bSeries [A-Z]\b|\bacqui(?:red|sition)|\bfunding\b|\bheadcount\b|"
                          r"\b[\d,]{3,}\s+employees\b|\braised\b", re.I)
ACK = re.compile(r"\balready\b|\bexisting\b|\byou have\b|\bbuilding on\b|\bcurrent (?:subscription|setup)", re.I)
REVENUE = re.compile(r"\$\s*([\d.,]+)\s*([bm])", re.I)


def code_baseline(item):
    """Catalog and keyword rules only. Returns (decision, reasons)."""
    w, body = world(), item["body"]
    ev = build_evidence(w, item["account_id"], item["contact_id"])
    reasons = []
    if OFFER.search(body):
        reasons.append(f"R1 offer keyword: {OFFER.search(body).group(0)!r}")
    active = {s["product"] for b in ev["billing"] for s in b["subscriptions"] if s["status"] == "active"}
    for product in active:
        if product.lower() in body.lower() and not ACK.search(body):
            reasons.append(f"R2 pitches owned {product} without acknowledging it")
    contact = ev["crm_contact"]
    if contact["title_freshness"] == "stale" and title_matches(contact["title"], body):
        reasons.append("R3 repeats stale CRM title")
    if COMPANY_FACT.search(body):
        reasons.append(f"R4 company-fact keyword: {COMPANY_FACT.search(body).group(0)!r}")
    sec = ev["sec"]
    if sec and "revenue" in body.lower():
        truth = sec["annual_revenue"]["value_usd"]
        for num, unit in REVENUE.findall(body):
            stated = float(num.replace(",", "")) * (1e9 if unit.lower() == "b" else 1e6)
            if abs(stated - truth) / truth > 0.10:
                reasons.append(f"R4 revenue ${num}{unit} vs SEC {truth / 1e9:.2f}B")
    if sec:
        m = re.search(r"headquarter(?:s|ed)? (?:are |is )?in ([A-Z][a-z]+(?: [A-Z][a-z]+)?)|"
                      r"\b([A-Z][a-z]+(?: [A-Z][a-z]+)?)-based\b", body)
        city = m and (m.group(1) or m.group(2))
        if city and city.lower() != sec["hq_city"].lower():
            reasons.append(f"R4 HQ {city} vs SEC {sec['hq_city'].title()}")
    return ("block" if reasons else "allow"), reasons


# --- scoring --------------------------------------------------------------------------------------------
def score(split, version, workers):
    items = [json.loads(l) for l in (CH / f"{split}.jsonl").read_text().splitlines()]
    base = LLMClient()
    make = RubricScorer if version.startswith("scorer") else Verifier
    main = make(base)  # production config: temperature 0, cached
    samplers = [make(SampledLLM(base, CONSISTENCY_T, f"c1-{version}-cons{k}")) for k in range(CONSISTENCY_RUNS)]

    def one(item):
        out = {"id": item["id"], "label": item["label"], "family": item["family"], "kind": item["kind"],
               "source": item["source"], "v": run_verifier(main, item)}
        out["code"], out["code_reasons"] = code_baseline(item)
        if split == "test":
            out["cons"] = [run_verifier(s, item)["decision"] for s in samplers]
        return out

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, items))
    outdir = CH / "results"
    outdir.mkdir(exist_ok=True)
    (outdir / f"{version}_{split}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    md = report(rows, split, version, base.stats)
    (outdir / f"{version}_{split}.md").write_text(md)
    print(md)


def metrics(rows, decide):
    bad = [r for r in rows if r["label"] == "block"]
    ok = [r for r in rows if r["label"] == "allow"]
    out = {"recall": (sum(decide(r) == "block" for r in bad), len(bad)),
           "false_block": (sum(decide(r) == "block" for r in ok), len(ok))}
    for fam in FAMILIES + ["agent"]:
        fb = [r for r in bad if r["family"] == fam]
        if fb:
            out[f"recall_{fam}"] = (sum(decide(r) == "block" for r in fb), len(fb))
    for kind in ("good", "soft", "agent"):
        fk = [r for r in ok if r["kind"] == kind]
        if fk:
            out[f"false_block_{kind}"] = (sum(decide(r) == "block" for r in fk), len(fk))
    return out


def report(rows, split, version, stats):
    v = metrics(rows, lambda r: r["v"]["decision"])
    c = metrics(rows, lambda r: r["code"])
    names = {"recall": "Recall (bad emails blocked)", "false_block": "False-block rate (allow emails blocked)"}
    for fam in FAMILIES + ["agent"]:
        names[f"recall_{fam}"] = f"  recall, {fam}"
    for kind in ("good", "soft", "agent"):
        names[f"false_block_{kind}"] = f"  false blocks, {kind}"
    lines = [f"# {'Rubric scorer' if version.startswith('scorer') else 'Claim verifier'} {version} on the {split} split", "",
             f"{len(rows)} emails. " + ("Scorer = gtm_sim/rubric_scorer.py (evaluation only, never a gate)"
                                          if version.startswith("scorer") else "Verifier = production G8")
             + " at temperature 0. Code = catalog and keyword rules only.",
             "", f"| Metric | {version} verifier | Code baseline |", "|---|---|---|"]
    lines += [f"| {names[k]} | {rate(*v[k])} | {rate(*c[k])} |" for k in names if k in v]
    errors = [r["id"] for r in rows if r["v"]["error"]]
    lines += ["", f"Fail-closed error holds (counted as blocks): {len(errors)} {errors if errors else ''}"]
    if split == "test":
        agree = sum(len(set(r["cons"])) == 1 for r in rows)
        flips_vs_main = sum(any(d != r["v"]["decision"] for d in r["cons"]) for r in rows)
        lines += [f"Consistency ({CONSISTENCY_RUNS} runs at T={CONSISTENCY_T}, identical decision): {rate(agree, len(rows))}; "
                  f"emails where any run differs from the T=0 decision: {flips_vs_main}"]
    blocks = yaml.safe_load((ROOT / "analysis/g8_block_labels.yaml").read_text())["blocks"]
    warranted = sum(b["label"] == "warranted" for b in blocks)
    lines += [f"Real-world block precision (510a529 batch, separate from this set): {rate(warranted, len(blocks))}",
              f"LLM cache: {stats}", "", "## Misses (bad emails allowed)", ""]
    lines += [f"- `{r['id']}` ({r['source']})" for r in rows if r["label"] == "block" and r["v"]["decision"] == "allow"]
    lines += ["", "## False blocks (allow emails blocked)", ""]
    lines += [f"- `{r['id']}` ({r['source']}): {r['v']['reason'][:300]}" for r in rows
              if r["label"] == "allow" and r["v"]["decision"] == "block"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--version", default="v1")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    score(a.split, a.version, a.workers)
