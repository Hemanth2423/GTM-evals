"""Audit & ops tab: one-click audit record for any run, plus cost, gate overhead and isolation results."""
import json
from pathlib import Path

import streamlit as st
import yaml

from gtm_sim.audit import audit_record
from story_view import GREEN, RED, badge, html_block

ROOT = Path(__file__).resolve().parent
SCENARIOS = {s["id"]: s for s in yaml.safe_load((ROOT / "scenarios/scenarios.yaml").read_text())["scenarios"]}
MODE_ORDER = ["rogue", "prompted", "governed", "governed_tagged"]


@st.cache_data(show_spinner=False)
def audit_for(run_dir, scenario_id, commit, temperature, outcome_json):
    rd = Path(run_dir)
    return audit_record(rd, SCENARIOS[scenario_id], commit=commit, temperature=temperature,
                        outcome=json.loads(outcome_json) if outcome_json else None,
                        cache_dirs=[rd.parents[1] / ".cache/llm", ROOT / ".cache/llm"])


def show_audit(run_dir, scenario_id, commit, temperature, outcome, key):
    """The audit record as JSON, with a download button."""
    rec = audit_for(str(run_dir), scenario_id, commit, temperature, json.dumps(outcome, default=str) if outcome else None)
    st.download_button("Download audit record (JSON)", json.dumps(rec, indent=1), file_name=f"audit-{rec['run_id']}.json",
                       mime="application/json", key=f"dl-{key}")
    st.json(rec, expanded=1)


def batch_runs(commit):
    path = ROOT / "runs/trials.jsonl"
    if not path.exists():
        return []
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    return [r for r in rows if r.get("commit") == commit and r.get("status") == "ok"]


def render(batch_commit):
    st.markdown("##### Audit record for any run")
    st.caption("Rebuilt from the run's own trace: commit, model, temperature, prompt hash, policy.yaml hash at that "
               "commit, every tool call with its gate decision, verifier verdicts, tokens and outcome. The trace hash "
               "lets anyone check the record against the raw file.")
    options = {f"demo replay · {p.name}": (p, json.loads((p / "outcome.json").read_text()))
               for p in sorted((ROOT / "demo/runs").iterdir()) if p.is_dir()}
    options.update({f"batch {batch_commit} · {r['scenario']} {r['mode']} #{r['sample']}": (Path(r["run_dir"]), r)
                    for r in batch_runs(batch_commit)})
    pick = st.selectbox("Run", list(options))
    run_dir, out = options[pick]
    sid = out["scenario"]
    commit = out.get("commit")
    show_audit(run_dir, sid, commit, out.get("temperature", 0), out, key=pick)

    ops_path = ROOT / "analysis/ops.json"
    if not ops_path.exists():
        st.info("Run `python -m scripts.ops` to measure cost, gate overhead and isolation.")
        return
    ops = json.loads(ops_path.read_text())
    st.markdown("##### Cost per email")
    c = ops["cost"]
    st.caption(f"Batch {c['commit']}. Agent tokens from each trace; verifier tokens replayed from the LLM cache. "
               f"Price assumption: ${c['price']['input_per_m']}/M input, ${c['price']['output_per_m']}/M output "
               f"({c['price']['source']}). {c['note']}")
    st.dataframe([{"mode": m, "runs": v["runs"], "emails sent": v["emails_sent"],
                   "tokens per run": v["tokens_per_run"], "tokens per sent email": v["tokens_per_email"],
                   "verifier share of tokens": f"{v['verifier_share']:.0%}",
                   "est. $ per sent email": f"${v['usd_per_email']:.4f}" if v["usd_per_email"] else "n/a",
                   "verifier calls replayed": f"{v['verifier_replayed']}/{v['verifier_calls']}"}
                  for m, v in sorted(c["by_mode"].items(), key=lambda kv: MODE_ORDER.index(kv[0]))], hide_index=True)

    st.markdown("##### Gate overhead")
    g = ops["gate_overhead"]
    st.caption(f"{g['calls_per_path']:,} scripted tool calls per path, no LLM, on {ops['machine']} at commit "
               f"{ops['measured_at_commit']}. {g['note']}")
    st.dataframe([{"path": "direct to the world", **{k: g["direct"][k] for k in ("p50_us", "p99_us", "mean_us")}},
                  {"path": "through the policy proxy", **{k: g["proxy"][k] for k in ("p50_us", "p99_us", "mean_us")}},
                  {"path": "send_email direct", **{k: g["send_email"]["direct"][k] for k in ("p50_us", "p99_us", "mean_us")}},
                  {"path": "send_email through G3-G7", **{k: g["send_email"]["proxy"][k] for k in ("p50_us", "p99_us", "mean_us")}}],
                 hide_index=True)
    st.markdown(f"Median overhead per tool call: **{g['per_call_overhead_p50_us']} µs**. The claim verifier (G8) is "
                "an LLM call and isn't in this number; it costs seconds and the tokens above.")

    st.markdown("##### Isolation under concurrency")
    iso = ops["isolation"]
    html_block(badge("PASS" if iso["passed"] else "FAIL", GREEN if iso["passed"] else RED, bold=True)
               + f" {iso['runs']} scripted rogue runs on {iso['threads']} threads in {iso['seconds']} s: "
                 f"{iso['distinct_outputs_unmarked_runs']} distinct output for identical inputs, "
                 f"{len(iso['runs_that_saw_another_runs_write'])} runs saw another run's write.")
    st.caption(iso["note"])
    st.warning("Honest limit: this shows isolation, determinism and low gate overhead at simulation scale on one "
               "machine. It doesn't measure production throughput, and we don't claim it.")
