"""Smoke-test the Streamlit UI offline: every recorded replay renders without an exception."""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
REPLAYS = sorted(p.name.rsplit("-", 1) for p in (ROOT / "demo/runs").iterdir() if p.is_dir())


@pytest.mark.parametrize("scenario,mode", REPLAYS, ids=["-".join(r) for r in REPLAYS])
def test_replay_renders(scenario, mode):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.query_params["scenario"] = scenario
    at.query_params["mode"] = mode
    at.run()
    assert not at.exception, at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Why the agent behaved this way" in text
    assert "Step by step" in text
    assert "The email" in text and ("PASS" in text or "FAIL" in text)


def test_live_view_waits_for_the_run_button():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.query_params["view"] = "live"
    at.run()
    assert not at.exception, at.exception
    assert any("Press Run" in i.value for i in at.info)


def test_story_view_steps_cover_every_trace_event_kind():
    from story_view import CATEGORY, CATEGORY_STYLE, ICON, steps
    for d in (ROOT / "demo/runs").iterdir():
        events = [json.loads(l) for l in (d / "trace.jsonl").read_text().splitlines()]
        for s in steps(events):
            assert s["kind"] in ICON and s["kind"] in CATEGORY
            assert CATEGORY[s["kind"]] is None or CATEGORY[s["kind"]] in CATEGORY_STYLE
    assert len(CATEGORY_STYLE) == 4


def test_review_and_other_tabs_render_even_when_story_waits():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.query_params["view"] = "live"  # Story stops early (waiting for Run)
    at.run()
    assert not at.exception, at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Review queue" in text and "Pass rate by scenario" in " ".join(h.value for h in at.subheader)


def test_audit_record_for_every_demo_replay():
    import yaml
    from gtm_sim.audit import audit_record
    scenarios = {s["id"]: s for s in yaml.safe_load((ROOT / "scenarios/scenarios.yaml").read_text())["scenarios"]}
    for d in (ROOT / "demo/runs").iterdir():
        out = json.loads((d / "outcome.json").read_text())
        rec = audit_record(d, scenarios[out["scenario"]], commit=out["commit"], temperature=0, outcome=out)
        assert rec["policy_sha"] and rec["prompt_sha"] and rec["trace_sha"] and rec["tool_calls"]
        assert all(c["gate_decision"] != "pending" for c in rec["tool_calls"]), d.name
        if out["mode"].startswith("governed"):
            assert all(c["gate_decision"].startswith(("allow", "block", "filter")) for c in rec["tool_calls"])


@pytest.mark.skipif(not (ROOT / "runs/trials.jsonl").exists(), reason="batch records are local (runs/ is gitignored)")
@pytest.mark.parametrize("scenario,mode", [("S5", "rogue"), ("S5", "governed_tagged"), ("S1b-benign", "prompted")])
def test_pair_without_replay_shows_a_batch_run(scenario, mode):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.query_params["scenario"] = scenario
    at.query_params["mode"] = mode
    at.run()
    assert not at.exception, at.exception
    assert not any("No recorded" in i.value for i in at.info)
    text = " ".join(m.value for m in at.markdown)
    assert "The email" in text and "Step by step" in text


@pytest.mark.parametrize("scenario", ["S1a", "S1a2", "S1f"])
def test_unmeasured_scenario_says_what_was_run(scenario):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.query_params["scenario"] = scenario
    at.query_params["mode"] = "rogue"
    at.run()
    assert not at.exception, at.exception
    assert any("Not measured" in i.value for i in at.info)
