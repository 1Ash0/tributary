"""The playground export publishes metadata only (ADR-007): no row values, no tool-result bodies."""

from __future__ import annotations

import json
from pathlib import Path

from tools import export_web


def test_suggestion_bodies_keep_the_verdict_and_drop_everything_else() -> None:
    body = {
        "model": "m",
        "provider": "groq",
        "status": "suggested",
        "prompt": "SELECT email FROM pii.customer_contacts -- secret@example.com",
        "rows": [["secret@example.com"]],
        "value": {"is_pii": True, "kind": "email", "sample": "secret@example.com", "confidence": 0.9},
    }
    out = export_web._safe_body("pii_classification", body)
    assert out == {"model": "m", "provider": "groq", "status": "suggested", "is_pii": True, "kind": "email"}
    assert "secret@example.com" not in json.dumps(out)


def test_raw_events_keep_structure_and_lineage_but_no_data(tmp_path: Path) -> None:
    event = {
        "eventType": "COMPLETE",
        "eventTime": "2026-12-11T00:00:00Z",
        "producer": "p",
        "job": {"name": "dag.task"},
        "run": {"runId": "r1", "facets": {"sql": {"query": "select 1"}}},
        "inputs": [{"namespace": "n", "name": "raw.customers", "facets": {"dataQualityMetrics": {"rowCount": 5}}}],
        "outputs": [
            {
                "namespace": "n",
                "name": "stg.customers",
                "facets": {
                    "schema": {"fields": [{"name": "email", "type": "text"}]},
                    "columnLineage": {"fields": {"email": {"inputFields": []}}},
                    "sampleRows": {"rows": [["secret@example.com"]]},
                },
            }
        ],
    }
    events = tmp_path / "datasets" / "events"
    events.mkdir(parents=True)
    (events / "openlineage.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
    out = export_web.raw_sources(tmp_path, {"ol:openlineage.jsonl:0", "estate:sql:dbt:stg.customers"})
    assert list(out) == ["ol:openlineage.jsonl:0"]
    e = out["ol:openlineage.jsonl:0"]
    assert e["outputs"][0] == {
        "namespace": "n",
        "name": "stg.customers",
        "columnLineage": {"email": {"inputFields": []}},
        "schema": ["email"],
    }
    assert e["facets"] == ["sql"]  # facet names only, never their bodies
    assert "secret@example.com" not in json.dumps(out) and "rowCount" not in json.dumps(out)


def test_lineage_export_is_names_and_labels_only() -> None:
    manifest = {
        "column_edges": [{"src": "a.t.x", "dst": "b.t.x", "type": "identity", "model": "b.t"}],
        "indirect_edges": [{"src": "a.t.y", "dst_dataset": "b.t", "type": "filter"}],
        "pii": [{"column": "a.t.x", "kind": "email", "origin": "synthetic", "propagates_to": ["b.t.x"]}],
    }
    edges = [
        {"kind": "lineage_column", "provenance": "parsed-sql", "src_id": "a.t.x", "dst_id": "b.t.x"},
        {"kind": "accessed_by", "provenance": "runtime", "src_id": "a.t.x", "dst_id": "agent:a1"},
    ]
    out = export_web.lineage(manifest, edges)
    assert out["captured"] == {
        "parsed-sql": [{"src": "a.t.x", "dst": "b.t.x", "kind": "lineage_column", "type": None, "source_ref": None}]
    }
    assert out["pii"] == [{"column": "a.t.x", "kind": "email", "propagates_to": ["b.t.x"]}]


def test_ol_sample_is_valid_openlineage_without_sql_or_statistics(tmp_path: Path) -> None:
    event = {
        "eventType": "COMPLETE",
        "eventTime": "t",
        "producer": "p",
        "job": {"namespace": "n", "name": "dag.task", "facets": {"sql": {"query": "select secret"}}},
        "run": {"runId": "r", "facets": {"processing_engine": {"version": "x"}}},
        "inputs": [{"namespace": "n", "name": "raw.a", "facets": {"dataQualityMetrics": {"rowCount": 5}}}],
        "outputs": [
            {
                "namespace": "n",
                "name": "stg.a",
                "facets": {
                    "schema": {"fields": [{"name": "x", "type": "text", "description": "secret"}]},
                    "columnLineage": {"fields": {"x": {"inputFields": [{"namespace": "n", "name": "raw.a", "field": "x"}]}}},
                },
            }
        ],
    }
    (tmp_path / "results" / "runs").mkdir(parents=True)
    (tmp_path / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
    run = {"events_file": "events.jsonl", "event_lines_before": 0, "event_lines_after": 1}
    (tmp_path / "results" / "runs" / "r.json").write_text(json.dumps(run), encoding="utf-8")
    [e] = export_web.ol_sample(tmp_path)
    dumped = json.dumps(e)
    assert "secret" not in dumped and "rowCount" not in dumped and "processing_engine" not in dumped
    assert e["job"] == {"namespace": "n", "name": "dag.task"}
    assert e["outputs"][0]["facets"]["columnLineage"]["fields"]["x"]["inputFields"][0]["field"] == "x"
    assert e["inputs"][0]["facets"] == {}


def test_row_counts_fall_back_to_the_latest_full_audit(tmp_path: Path) -> None:
    audit = tmp_path / "results" / "data-audit"
    audit.mkdir(parents=True)
    gates = [
        {"gate": "DQ5", "metrics": {"a -> b": {"rows": 9}}},
        {"gate": "DQ6", "metrics": {"raw.orders": {"rows": 7}, "note": "x"}},
    ]
    (audit / "20260101T000000+0000_aaaaaaa.json").write_text(
        json.dumps({"gates": [{"gate": "DQ6", "metrics": {"raw.orders": {"rows": 1}}}]})
    )
    (audit / "20260102T000000+0000_bbbbbbb.json").write_text(json.dumps({"gates": gates}))
    (audit / "20260103T000000+0000_ccccccc_partial.json").write_text(json.dumps({"gates": []}))
    assert export_web.audit_row_counts(tmp_path) == {"raw.orders": 7}
    assert export_web.audit_row_counts(tmp_path / "missing") == {}


def test_arm_progress_counts_answers_per_arm_against_the_plan(tmp_path: Path) -> None:
    bundle = tmp_path / "E2_x"
    bundle.mkdir()
    cfg = {"config": {"repeats": 2, "arms": [{"name": "true_llm"}, {"name": "captured_llm"}]}}
    (bundle / "started.json").write_text(json.dumps(cfg))
    (bundle / "answers_true_llm_r0.jsonl").write_text("{}\n{}\n{}\n")
    (bundle / "answers_true_llm_r1.jsonl").write_text("{}\n")
    bank = tmp_path / "bank.jsonl"
    bank.write_text("{}\n{}\n\n{}\n")
    assert export_web.arm_progress(bundle, bank) == [
        {"name": "true_llm", "done": 4, "planned": 6},
        {"name": "captured_llm", "done": 0, "planned": 6},
    ]
    assert export_web.arm_progress(tmp_path / "missing", bank) == []
