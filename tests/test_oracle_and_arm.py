from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness.oracle import build_oracle
from harness.runner import experiment as ex
from tests.test_question_bank import M


def test_oracle_holds_truth_facts_in_its_own_dir(tmp_path: Path) -> None:
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps(M | {"indirect_edges": []}), encoding="utf-8")
    lh = build_oracle(tmp_path / "oracle", mp)
    kinds = {(e["kind"], e["provenance"]) for e in lh.current_edges()}
    assert ("lineage_column", "declared") in kinds and ("linked_term", "declared") in kinds
    assert all(str(e["source_ref"]).startswith("oracle:") for e in lh.current_edges())


@pytest.mark.docker
def test_faulted_arm_runs_end_to_end(tmp_path: Path) -> None:
    prompts = tmp_path / "p.jsonl"
    prompts.write_text(
        json.dumps({"id": "p1", "prompt": "Does column stg.customers.email contain personal data (PII)?"}) + "\n",
        encoding="utf-8",
    )
    arm = {"name": "drop_all_tags", "agent": "baseline", "faults": [{"recipe": "drop_tag", "n": 100}]}
    out = ex.run_arm(arm, prompts, tmp_path, seed=1, repeat=0)
    reply = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
    assert reply["reply"] == {"answer": False}  # every tag dropped in the copy, so the metadata says "not PII"
    assert json.loads((tmp_path / "faults_drop_all_tags_drop_tag.json").read_text(encoding="utf-8"))["injections"]
