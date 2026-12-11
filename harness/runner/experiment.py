"""C9 experiment runner: runs a preregistered experiment's arms and writes a result bundle.

    python -m harness.runner.experiment harness/configs/E2.yaml

Refuses unless (rule 8) the config's preregistration is registered and committed, and (rule 2) the latest full
`make data-audit` report passed. For each arm: build the arm's lakehouse (default, a faulted copy, or the oracle),
run the agent process (separate, truth-guarded), grade every reply in this process with the bank's checkers, and
compute accuracy with bootstrap CIs plus the configured paired comparisons. The bundle under results/bundles/
records commit, data version, bank hash, models, seeds, tier and every raw reply (rule 3).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from estate.checks.data_audit import ALL_GATES
from estate.score.e1 import preregistration_problem
from harness.faults.synthetic import copy_lakehouse, inject, write_log
from harness.questions import bank as qb
from harness.stats import ci, paired_difference
from tools.config import ROOT, git_state


def audit_problem(results: Path = ROOT / "results" / "data-audit") -> str | None:
    # Full reports are <stamp>_<commit>.json; partial runs end in _partial (estate/checks/data_audit.py).
    reports = sorted(p for p in results.glob("*.json") if not p.stem.endswith("_partial")) if results.exists() else []
    if not reports:
        return "no full data-audit report (run make data-audit)"
    rep = json.loads(reports[-1].read_text(encoding="utf-8"))
    ran = {g["gate"] for g in rep["gates"]}
    if ran != set(ALL_GATES):
        return f"latest data audit ({reports[-1].name}) did not run every gate: missing {sorted(set(ALL_GATES) - ran)}"
    bad = [g["gate"] for g in rep["gates"] if g["status"] != "pass"]
    return f"latest full data audit ({reports[-1].name}) has failing gates {bad}" if bad else None


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()


def arm_lakehouse(arm: dict[str, Any], work: Path, seed: int) -> tuple[Path, list[dict[str, Any]]]:
    kind = arm.get("lakehouse", "default")
    if kind == "default" and not arm.get("faults"):
        return ROOT / "datasets" / "lakehouse", []
    ready = work / f"lakehouse_{arm['name']}.ready.json"
    if ready.exists():  # resumed bundle: reuse the arm's lakehouse exactly as first built
        return work / f"lakehouse_{arm['name']}", json.loads(ready.read_text(encoding="utf-8"))
    root, log = _build_arm_lakehouse(arm, kind, work, seed)
    ready.write_text(json.dumps(log), encoding="utf-8")
    return root, log


def _build_arm_lakehouse(arm: dict[str, Any], kind: str, work: Path, seed: int) -> tuple[Path, list[dict[str, Any]]]:
    if kind == "oracle":
        from harness.oracle import build_oracle

        root = work / f"lakehouse_{arm['name']}"
        build_oracle(root)
        return root, []
    root = work / f"lakehouse_{arm['name']}"
    lh = copy_lakehouse(ROOT / "datasets" / "lakehouse", root)
    log: list[dict[str, Any]] = []
    for f in arm.get("faults", []):
        inj = inject(lh, f["recipe"], int(f["n"]), seed)
        write_log(work / f"faults_{arm['name']}_{f['recipe']}.json", inj, {"seed": seed, **f})
        log += [{"recipe": i.recipe, "target": i.target, "detail": i.detail} for i in inj]
    return root, log


QUOTA_EXIT = 75  # = harness.runner.agent.QUOTA_EXIT (not imported: that module installs the truth guard)


class ProviderPaused(RuntimeError):
    pass


def run_arm(arm: dict[str, Any], prompts: Path, work: Path, seed: int, repeat: int, key_name: str | None = None) -> Path:
    root, _ = arm_lakehouse(arm, work, seed)
    out = work / f"answers_{arm['name']}_r{repeat}.jsonl"
    cmd = [
        sys.executable,
        "-m",
        "harness.runner.agent",
        "--agent",
        arm["agent"],
        "--lakehouse",
        str(root),
        "--audit-lakehouse",  # audit rows go to the bundle: the lakehouse agents read never grows during a run
        str(work / f"audit_{arm['name']}_r{repeat}"),
        "--prompts",
        str(prompts),
        "--out",
        str(out),
        "--agent-id",
        f"{arm['name']}-r{repeat}",
        "--role",
        arm.get("role", "analyst"),
        "--clearances",
        ",".join(arm.get("clearances", [])),
    ]
    if arm.get("model"):
        cmd += ["--model", arm["model"]]
    if arm.get("no_context"):
        if arm["agent"] != "llm":
            raise ValueError("no_context applies to the llm agent only")
        cmd.append("--no-tools")
    env = os.environ | ({"GROQ_KEY_NAME": key_name} if key_name else {})
    rc = subprocess.run(cmd, cwd=ROOT, check=False, env=env).returncode
    if rc == QUOTA_EXIT:
        raise ProviderPaused(f"{arm['name']} r{repeat}: provider unavailable (quota or outage)")
    if rc:
        raise RuntimeError(f"agent for {arm['name']} r{repeat} exited {rc}")
    return out


def grade_file(answers: Path, questions: dict[str, qb.Question], manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """One grade per question in the bank. A question the agent never answered is graded as a wrong answer with
    an error, so an arm that crashes on hard questions is not scored on the easy ones only."""
    replies = {}
    for line in answers.read_text(encoding="utf-8").splitlines():
        if line.strip():
            a = json.loads(line)
            replies[a["id"]] = a
    out = []
    for q in questions.values():
        a = replies.get(q.id, {"reply": "", "error": "no answer recorded"})
        out.append({"id": q.id, "category": q.category, **qb.grade(q, a["reply"], manifest), "error": a.get("error")})
    return out


def summarise(grades: list[dict[str, Any]]) -> dict[str, Any]:
    acc = ci([float(g["correct"]) for g in grades])
    f1 = ci([float(g["f1"]) for g in grades])
    cats: dict[str, list[float]] = {}
    for g in grades:
        cats.setdefault(g["category"], []).append(float(g["correct"]))
    return {
        "n": len(grades),
        "accuracy": acc,
        "f1": f1,
        "errors": sum(1 for g in grades if g["error"]),
        "by_category": {c: ci(v) for c, v in sorted(cats.items())},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument(
        "--keys", default="", help="comma-separated key names, one per LLM arm round-robin; arms run in parallel"
    )
    ap.add_argument("--resume", type=Path, help="bundle directory of an interrupted run (same commit and config)")
    args = ap.parse_args(argv)
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    for problem in (preregistration_problem(ROOT / cfg["prereg"]), audit_problem()):
        if problem:
            print(f"{cfg['experiment']}: REFUSED: {problem}", file=sys.stderr)
            return 2
    manifest = json.loads(qb.MANIFEST.read_text(encoding="utf-8"))
    questions = {q.id: q for q in qb.load()}
    state = git_state(require=True)
    started = {"commit": state["commit"], "dirty": state["dirty"], "config": cfg}
    if args.resume:
        work = args.resume
        first = json.loads((work / "started.json").read_text(encoding="utf-8"))
        if {k: first[k] for k in ("commit", "dirty", "config")} != started:
            print(f"{cfg['experiment']}: REFUSED: resume needs the same commit, clean state and config", file=sys.stderr)
            return 2
    else:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        work = ROOT / "results" / "bundles" / f"{cfg['experiment']}_{stamp}_{git('rev-parse', '--short', 'HEAD')}"
        work.mkdir(parents=True)
        (work / "started.json").write_text(json.dumps(started | {"at": stamp}, indent=1), encoding="utf-8")
    keys = [k for k in args.keys.split(",") if k]
    llm_arms = [a for a in cfg["arms"] if a["agent"] == "llm"]
    key_of = {a["name"]: (keys[i % len(keys)] if keys else None) for i, a in enumerate(llm_arms)}

    def run_all_repeats(arm: dict[str, Any]) -> list[Path]:
        return [
            run_arm(arm, qb.PROMPTS, work, int(cfg["seed"]), rep, key_of.get(arm["name"]))
            for rep in range(int(cfg.get("repeats", 1)))
        ]

    answers: dict[str, list[Path]] = {}
    paused: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, len(cfg["arms"]))) as pool:  # arms are independent processes
        futures = {pool.submit(run_all_repeats, arm): arm["name"] for arm in cfg["arms"]}
        for fut, name in futures.items():
            try:
                answers[name] = fut.result()
            except ProviderPaused as exc:
                paused.append(str(exc))
    if paused:
        print(f"{cfg['experiment']}: PAUSED: {'; '.join(paused)}. Nothing was graded. Resume later with:", file=sys.stderr)
        keys_arg = f" --keys {args.keys}" if args.keys else ""
        print(f"  python -m harness.runner.experiment {args.config}{keys_arg} --resume {work}", file=sys.stderr)
        return 3
    arms: dict[str, Any] = {}
    per_q: dict[str, dict[str, float]] = {}
    for arm in cfg["arms"]:
        grades = []
        for rep, path in enumerate(answers[arm["name"]]):
            g = grade_file(path, questions, manifest)
            (work / f"grades_{arm['name']}_r{rep}.jsonl").write_text(
                "".join(json.dumps(x) + "\n" for x in g), encoding="utf-8"
            )
            grades += g
        arms[arm["name"]] = summarise(grades) | {"key_name": key_of.get(arm["name"])}
        by_id: dict[str, list[float]] = {}
        for row in grades:
            by_id.setdefault(row["id"], []).append(float(row["correct"]))
        per_q[arm["name"]] = {i: sum(v) / len(v) for i, v in by_id.items()}  # mean over repeats, not the last one
    comparisons = {f"{a}-{b}": paired_difference(per_q[a], per_q[b]) for a, b in cfg.get("compare", [])}
    bundle = {
        "experiment": cfg["experiment"],
        "prereg": cfg["prereg"],
        **git_state(require=True),
        "data_version": manifest["content_sha256"],
        "tier": manifest["tier"],
        "bank_sha256": qb.bank_sha256(list(questions.values())),
        "seed": cfg["seed"],
        "config": cfg,
        "arms": arms,
        "comparisons": comparisons,
        "finished_at": datetime.now(UTC).isoformat(),
    }
    (work / "bundle.json").write_text(json.dumps(bundle, indent=2, default=str), encoding="utf-8")
    print(
        json.dumps(
            {
                "bundle": str(work.relative_to(ROOT)),
                "arms": {k: v["accuracy"] for k, v in arms.items()},
                "comparisons": comparisons,
            },
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
