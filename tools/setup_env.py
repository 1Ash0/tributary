"""`make setup`: build the pinned Python environments and verify the pinned Docker images (ADR-002, ADR-012).

Standard library only, because it runs before any environment exists.

    python -m tools.setup_env                 # build envs, then verify Docker images
    python -m tools.setup_env --verify-only   # change nothing; report drift from the pins
    python -m tools.setup_env --skip-docker   # Python environments only

Exit codes: 0 all good, 1 drift or a failed step, 2 Docker unreachable (and not skipped).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
Config = dict[str, Any]  # parsed tributary.toml


def normalize(name: str) -> str:
    """PEP 503 name normalisation, so `PyYAML`, `pyyaml` and `py_yaml` compare equal."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_pins(text: str) -> dict[str, str]:
    """Parse `name==version` lines; comments and blank lines are ignored. Anything else is an error."""
    pins: dict[str, str] = {}
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name, sep, version = line.partition("==")
        if not sep or not name.strip() or not version.strip() or any(c in line for c in "<>!~;@ "):
            raise ValueError(f"line {lineno}: not an exact pin: {raw!r}")
        key = normalize(name.strip())
        if key in pins and pins[key] != version.strip():
            raise ValueError(f"line {lineno}: {key} pinned twice with different versions")
        pins[key] = version.strip()
    return pins


def merge_pins(texts: list[str]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for text in texts:
        for name, version in parse_pins(text).items():
            if merged.get(name, version) != version:
                raise ValueError(f"{name}: conflicting pins {merged[name]} and {version}")
            merged[name] = version
    return merged


@dataclass(frozen=True)
class Drift:
    missing: dict[str, str]  # pinned but not installed
    wrong: dict[str, tuple[str, str]]  # name -> (pinned, installed)
    extra: dict[str, str]  # installed but not pinned

    @property
    def clean(self) -> bool:
        return not (self.missing or self.wrong or self.extra)

    def lines(self) -> list[str]:
        out = [f"missing {n}=={v}" for n, v in sorted(self.missing.items())]
        out += [f"wrong   {n}: pinned {p}, installed {i}" for n, (p, i) in sorted(self.wrong.items())]
        out += [f"extra   {n}=={v}" for n, v in sorted(self.extra.items())]
        return out


def compare(pinned: dict[str, str], installed: dict[str, str], allow_extra: bool = False) -> Drift:
    return Drift(
        missing={n: v for n, v in pinned.items() if n not in installed},
        wrong={n: (v, installed[n]) for n, v in pinned.items() if n in installed and installed[n] != v},
        extra={} if allow_extra else {n: v for n, v in installed.items() if n not in pinned},
    )


def run(cmd: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def setup_python_envs(cfg: Config, verify_only: bool) -> bool:
    paths, ok = cfg["paths"], True
    uv = shutil.which("uv")
    if uv is None:
        print("FAIL uv not found on PATH (ADR-002 uses uv 0.11.3)")
        return False
    env = {**os.environ, "UV_CACHE_DIR": str(ROOT / paths["uv_cache_dir"])}
    for name, spec in cfg["envs"].items():
        venv = ROOT / paths["venvs_dir"] / name
        pin_files = [ROOT / p for p in spec["pins"]]
        pinned = merge_pins([p.read_text(encoding="utf-8") for p in pin_files])
        if not verify_only:
            if not venv_python(venv).exists():
                r = run([uv, "venv", "--python", cfg["python"]["version"], str(venv)], env)
                if r.returncode:
                    print(f"FAIL {name}: uv venv\n{r.stderr}")
                    ok = False
                    continue
            # `pip sync` installs exactly the pins and removes anything else.
            r = run([uv, "pip", "sync", "--python", str(venv_python(venv)), *map(str, pin_files)], env)
            if r.returncode:
                print(f"FAIL {name}: uv pip sync\n{r.stderr}")
                ok = False
                continue
        if not venv_python(venv).exists():
            print(f"FAIL {name}: no environment at {venv} (run make setup)")
            ok = False
            continue
        r = run([uv, "pip", "freeze", "--python", str(venv_python(venv))], env)
        installed = parse_pins("\n".join(ln for ln in r.stdout.splitlines() if "==" in ln))
        drift = compare(pinned, installed)
        print(
            f"{'ok  ' if drift.clean else 'FAIL'} env {name}: {len(pinned)} pins, {len(installed)} installed"
        )
        for line in drift.lines():
            print(f"     {line}")
        ok &= drift.clean
    return ok


def docker_ok() -> bool:
    return (
        shutil.which("docker") is not None
        and run(["docker", "info", "--format", "{{.ServerVersion}}"]).returncode == 0
    )


def image_digest(image: str) -> str | None:
    r = run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image])
    if r.returncode:
        return None
    digests = [d for d in json.loads(r.stdout) if d.split("@")[0] == image.split(":")[0]]
    return digests[0].split("@", 1)[1] if digests else None


def setup_docker(cfg: Config, verify_only: bool) -> bool:
    dcfg, ok = cfg["docker"], True
    digests_file = ROOT / dcfg["digests_file"]
    recorded = parse_digests(digests_file.read_text(encoding="utf-8")) if digests_file.exists() else {}
    for image in (dcfg["postgres_image"], dcfg["airflow_image"]):
        digest = image_digest(image)
        if digest is None and not verify_only:
            print(f"pull {image} (large; may take a while)")
            if run(["docker", "pull", image]).returncode:
                print(f"FAIL could not pull {image}")
                ok = False
                continue
            digest = image_digest(image)
        if digest is None:
            print(f"FAIL {image}: not present locally")
            ok = False
            continue
        if image in recorded and recorded[image] != digest:
            print(f"FAIL {image}: digest {digest} differs from recorded {recorded[image]} (tag moved?)")
            ok = False
            continue
        print(f"ok   image {image} {digest}")
        recorded[image] = digest
    if ok and not verify_only:
        digests_file.write_text(format_digests(recorded), encoding="utf-8", newline="\n")
    if ok:
        ok = verify_airflow_image(cfg)
    return ok


def parse_digests(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            image, digest = line.split()
            out[image] = digest
    return out


def format_digests(digests: dict[str, str]) -> str:
    header = "# Docker images verified by `make setup` (ADR-002). image digest\n"
    return header + "".join(f"{i} {d}\n" for i, d in sorted(digests.items()))


def verify_airflow_image(cfg: Config) -> bool:
    dcfg = cfg["docker"]
    pinned = parse_pins((ROOT / dcfg["airflow_pins"]).read_text(encoding="utf-8"))
    r = run(["docker", "run", "--rm", "--entrypoint", "python", dcfg["airflow_image"], "-m", "pip", "freeze"])
    if r.returncode:
        print(f"FAIL could not list packages in {dcfg['airflow_image']}\n{r.stderr[-2000:]}")
        return False
    installed = parse_pins("\n".join(ln for ln in r.stdout.splitlines() if "==" in ln and "@" not in ln))
    drift = compare(pinned, installed, allow_extra=True)
    key = {normalize(k) for k in dcfg["airflow_key_packages"]}
    key_bad = [ln for ln in drift.lines() if ln.split()[1].split("==")[0].rstrip(":") in key]
    print(f"{'ok  ' if not key_bad else 'FAIL'} airflow image: {len(key)} key packages checked")
    for line in key_bad:
        print(f"     {line}")
    other = [ln for ln in drift.lines() if ln not in key_bad]
    if other:
        print(f"note airflow image differs from {dcfg['airflow_pins']} on {len(other)} non-key packages:")
        for line in other:
            print(f"     {line}")
    return not key_bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verify-only", action="store_true", help="change nothing; report drift")
    ap.add_argument("--skip-docker", action="store_true", help="skip Docker image checks")
    args = ap.parse_args(argv)
    cfg = tomllib.loads((ROOT / "tributary.toml").read_text(encoding="utf-8"))
    ok = setup_python_envs(cfg, args.verify_only)
    if not args.skip_docker:
        if not docker_ok():
            print("FAIL Docker daemon not reachable: start Docker Desktop, or pass --skip-docker")
            return 2
        ok &= setup_docker(cfg, args.verify_only)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
