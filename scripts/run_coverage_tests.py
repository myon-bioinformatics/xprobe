#!/usr/bin/env python3
"""Run xprobe pytest coverage suite with safe non-Linux suite selection via vendored cli_args."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE_NAME = re.compile(r"^[a-z_]+$")


if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))
from scripts.xprobe_support import load_vendored


def build_pytest_args(
    root: Path,
    *,
    runner_os: str,
    run_all: str,
    selected_suites: str,
    repository: str,
) -> list[str]:
    """Build uv run --locked pytest argv; Linux always enforces full 90% branch coverage."""
    paths: list[str] = []
    if run_all == "false" and runner_os != "Linux":
        try:
            suites = json.loads(selected_suites)
        except ValueError:
            suites = None
        if isinstance(suites, list) and suites and all(
            isinstance(name, str) and SUITE_NAME.fullmatch(name) for name in suites
        ):
            candidates = [Path("tests", f"test_{name}.py") for name in suites]
            if all((root / candidate).is_file() for candidate in candidates):
                paths = [candidate.as_posix() for candidate in candidates]
    args = [
        "uv", "run", "--locked", "pytest",
        "-p", "scripts.xprobe_pytest",
        "--xprobe-jsonl=reports/pytest-events.jsonl",
        f"--xprobe-repository={repository}",
        "--cov=xprobe", "--cov-branch", "--cov-report=term-missing",
        "--junitxml=reports/junit.xml",
    ]
    if not paths:
        args.append("--cov-fail-under=90")
    else:
        args.extend(paths)
    return args


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner-os", default=os.environ.get("RUNNER_OS", "Linux"))
    parser.add_argument("--run-all", default=os.environ.get("RUN_ALL", "true"))
    parser.add_argument("--selected-suites", default=os.environ.get("SELECTED_SUITES", "[]"))
    parser.add_argument("--repository", default=os.environ.get("XPROBE_REPOSITORY", "myon-bioinformatics/xprobe"))
    args = parser.parse_args(argv)
    argv_cmd = build_pytest_args(
        ROOT,
        runner_os=args.runner_os,
        run_all=args.run_all,
        selected_suites=args.selected_suites,
        repository=args.repository,
    )
    cli_args = load_vendored("xprobe_cli_args", "vendor/cli_args.py")
    result = cli_args.run_command(cli_args.Command(argv_cmd), cwd=ROOT, capture=False)
    return 0 if result.returncode is None else result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
