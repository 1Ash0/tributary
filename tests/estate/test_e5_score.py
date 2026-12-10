from estate.score.e5 import score, truth_tags


def test_truth_and_score() -> None:
    t = truth_tags({"pii": [{"column": "pii.a.e", "kind": "email", "propagates_to": ["stg.a.e"]}]})
    assert t == {("pii.a.e", "pii:email"), ("stg.a.e", "pii:email")}
    s = score({("pii.a.e", "pii:email"), ("x", "pii:email")}, t)
    assert (s["tp"], s["fp"], s["fn"]) == (1, 1, 1) and s["missed"] == [("stg.a.e", "pii:email")]
