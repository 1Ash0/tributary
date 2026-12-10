"""Truth manifest: built from the spec, valid (DQ7), deterministic (DQ11), and right on known facts."""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from estate.checks.manifest_validity import find_cycle, validate_manifest
from estate.generator.manifest import build_manifest

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "estate" / "spec"


@pytest.fixture(scope="module")
def manifest() -> dict[str, Any]:
    return build_manifest(SPEC)


def edges_into(m: dict[str, Any], dst: str) -> set[tuple[str, str]]:
    return {(e["src"], e["type"]) for e in m["column_edges"] if e["dst"] == dst}


def test_manifest_passes_dq7(manifest: dict[str, Any]) -> None:
    assert validate_manifest(manifest) == []


def test_same_spec_same_hash_across_processes(manifest: dict[str, Any]) -> None:
    code = "from pathlib import Path; from estate.generator.manifest import build_manifest; "
    code += f"print(build_manifest(Path(r'{SPEC}'))['content_sha256'])"
    hashes = set()
    for seed in ("1", "2"):  # different string-hash seeds: set iteration order changes, output must not
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, env=env, check=True
        )
        hashes.add(out.stdout.strip())
    assert hashes == {manifest["content_sha256"]}


def test_spec_change_changes_hash(tmp_path: Path, manifest: dict[str, Any]) -> None:
    spec = tmp_path / "spec"
    shutil.copytree(SPEC, spec)
    metrics = spec / "metrics.yaml"
    metrics.write_text(
        metrics.read_text(encoding="utf-8").replace("Gross merchandise value", "GMV"), encoding="utf-8"
    )
    assert build_manifest(spec)["content_sha256"] != manifest["content_sha256"]


def test_line_endings_do_not_change_hash(tmp_path: Path, manifest: dict[str, Any]) -> None:
    spec = tmp_path / "spec"
    shutil.copytree(SPEC, spec)
    for f in spec.glob("*.yaml"):
        f.write_bytes(f.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert build_manifest(spec)["content_sha256"] == manifest["content_sha256"]


def test_pii_propagation_matches_spec_perturbation_sample(manifest: dict[str, Any]) -> None:
    sample = yaml.safe_load((SPEC / "pii.yaml").read_text(encoding="utf-8"))["perturbation_sample"]
    by_col = {p["column"]: set(p["propagates_to"]) for p in manifest["pii"]}
    for s in sample:
        assert by_col[s["source"]] == set(s["expected_downstream"])


def test_aggregation_stops_pii(manifest: dict[str, Any]) -> None:
    reached = {t for p in manifest["pii"] for t in p["propagates_to"]}
    assert not any(t.startswith("mart.monthly_kpis.") for t in reached)


def test_decided_columns_have_the_decided_inputs(manifest: dict[str, Any]) -> None:
    # D4: monthly review score comes from reviews, not from per-order averages.
    assert edges_into(manifest, "mart.monthly_kpis.avg_review_score") == {
        ("stg.reviews.review_score", "aggregation")
    }
    # Window tiebreak column is an input of the PII window columns.
    assert ("mart.dim_customers.customer_id", "window") in edges_into(
        manifest, "mart.customer_contact_list.email"
    )
    # D3: category_daily is filtered to counted orders.
    assert {
        "src": "mart.fct_orders.counts_for_gmv",
        "dst_dataset": "mart.category_daily",
        "type": "filter",
    } in manifest["indirect_edges"]


def test_task_lists_do_not_create_cross_product_table_edges(manifest: dict[str, Any]) -> None:
    pairs = {(e["src"], e["dst"]) for e in manifest["table_edges"]}
    assert ("raw.orders", "stg.customers") not in pairs  # both in dbt_build_staging, but unrelated
    assert ("raw.customers", "stg.customers") in pairs
    assert ("file:raw/olist/olist_orders_dataset.csv", "raw.orders") in pairs


def test_every_model_column_has_lineage_or_says_why(manifest: dict[str, Any]) -> None:
    dsts = {e["dst"] for e in manifest["column_edges"]}
    for d in manifest["datasets"]:
        if d["layer"] in ("raw", "pii"):
            continue
        for c in d["columns"]:
            ref = f"{d['name']}.{c['name']}"
            assert ref in dsts or c["type"] == "transformation", ref


def test_hand_edit_is_detected(manifest: dict[str, Any]) -> None:
    edited = copy.deepcopy(manifest)
    edited["metrics"][0]["sql"] = "select 1"
    assert any("content_sha256" in p for p in validate_manifest(edited))


def test_manifest_is_json_serialisable(manifest: dict[str, Any]) -> None:
    assert json.loads(json.dumps(manifest)) == manifest


# --------------------------------------------------------------------------- DQ7 negative cases


def broken(manifest: dict[str, Any], mutate: Any) -> list[str]:
    m = copy.deepcopy(manifest)
    mutate(m)
    return validate_manifest(m)


def test_dq7_dangling_column_edge(manifest: dict[str, Any]) -> None:
    probs = broken(manifest, lambda m: m["column_edges"][0].update(src="stg.orders.nope"))
    assert any("stg.orders.nope does not exist" in p for p in probs)


def test_dq7_cycle(manifest: dict[str, Any]) -> None:
    probs = broken(
        manifest,
        lambda m: m["table_edges"].append({"src": "mart.monthly_kpis", "dst": "stg.orders", "via": "model"}),
    )
    assert any("cycle" in p for p in probs)


def test_dq7_pii_flag_disagrees_with_propagation(manifest: dict[str, Any]) -> None:
    def unflag(m: dict[str, Any]) -> None:
        cols = next(d for d in m["datasets"] if d["name"] == "mart.dim_customers")["columns"]
        next(c for c in cols if c["name"] == "email").pop("pii")

    assert any("not flagged pii" in p for p in broken(manifest, unflag))


def test_dq7_pii_flag_without_source(manifest: dict[str, Any]) -> None:
    def flag(m: dict[str, Any]) -> None:
        cols = next(d for d in m["datasets"] if d["name"] == "mart.dim_customers")["columns"]
        next(c for c in cols if c["name"] == "city")["pii"] = True

    assert any("mart.dim_customers.city is flagged pii" in p for p in broken(manifest, flag))


def test_dq7_dangling_glossary_link(manifest: dict[str, Any]) -> None:
    probs = broken(manifest, lambda m: m["glossary"][0]["links"].append("mart.fct_orders.gone"))
    assert any("glossary" in p and "gone" in p for p in probs)


def test_dq7_value_type_on_indirect_edge(manifest: dict[str, Any]) -> None:
    probs = broken(manifest, lambda m: m["indirect_edges"][0].update(type="identity"))
    assert any("is not indirect" in p for p in probs)


def test_find_cycle() -> None:
    assert find_cycle([("a", "b"), ("b", "c")]) is None
    assert find_cycle([("a", "b"), ("b", "c"), ("c", "a")]) == ["a", "b", "c", "a"]
    assert find_cycle([("a", "a")]) == ["a", "a"]
