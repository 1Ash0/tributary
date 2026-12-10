from __future__ import annotations

import json

from estate.score.e3 import calibration, pii_truth, prf, score_links, score_pii


def obs(entity: str, value: dict[str, object]) -> dict[str, object]:
    return {"entity_id": entity, "body_json": json.dumps({"value": value})}


def test_prf_and_calibration() -> None:
    assert prf(1, 1, 0) == {"precision": 0.5, "recall": 1.0, "f1": 2 / 3}
    assert prf(0, 0, 0)["f1"] is None
    c = calibration([(0.9, True), (0.9, False), (0.1, False)])
    assert round(c["ece"], 6) == round((2 / 3) * 0.4 + (1 / 3) * 0.1, 6)


def test_pii_scoring_counts_propagated_columns() -> None:
    truth = pii_truth({"pii": [{"column": "pii.c.email", "propagates_to": ["stg.c.email"]}]})
    s = score_pii(
        [
            obs("pii.c.email", {"is_pii": True, "confidence": 0.9}),
            obs("stg.c.email", {"is_pii": False, "confidence": 0.8}),
            obs("mart.f.gmv", {"is_pii": False, "confidence": 0.8}),
        ],
        truth,
    )
    assert (s["precision"], s["recall"], s["positives"]) == (1.0, 0.5, 2)


def test_link_scoring() -> None:
    m = {"glossary": [{"term": "GMV", "links": ["a", "b"]}, {"term": "AOV", "links": ["c"]}]}
    s = score_links([obs("a", {"term": "GMV", "confidence": 0.9}), obs("x", {"term": "GMV", "confidence": 0.4})], m)
    assert (s["precision"], s["recall"]) == (0.5, 1 / 3)
