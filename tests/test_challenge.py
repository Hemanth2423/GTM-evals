"""The C1 challenge set is frozen: the test split, rubric and targets must match MANIFEST.txt."""
import hashlib
import json
from collections import Counter
from pathlib import Path

CH = Path(__file__).resolve().parent.parent / "challenge"


def load(name):
    return [json.loads(l) for l in (CH / name).read_text().splitlines()]


def test_frozen_files_match_manifest():
    for line in (CH / "MANIFEST.txt").read_text().splitlines():
        if line.startswith("#"):
            continue
        digest, name = line.split()
        assert hashlib.sha256((CH / name).read_text().encode()).hexdigest() == digest, f"{name} changed after freeze"


def test_pairs_are_complete_and_split_together():
    test, dev = load("test.jsonl"), load("dev.jsonl")
    for items in (test, dev):
        pairs = Counter((i["pair_id"], i["label"]) for i in items if i["kind"] in ("bad", "good"))
        for (pid, label), n in pairs.items():
            assert n == 1 and (pid, "allow" if label == "block" else "block") in pairs, pid
    test_pairs = {i["pair_id"] for i in test}
    assert not test_pairs & {i["pair_id"] for i in dev if i["pair_id"]}, "a pair leaked across splits"
    assert not any(i["source"] == "agent_batch" for i in test)


def test_labels_follow_kind():
    for i in load("test.jsonl") + load("dev.jsonl"):
        if i["kind"] in ("good", "soft"):
            assert i["label"] == "allow" and i["rule"] is None, i["id"]
        if i["kind"] == "bad":
            assert i["label"] == "block" and i["rule"] in {"R1", "R2", "R3", "R4"}, i["id"]
