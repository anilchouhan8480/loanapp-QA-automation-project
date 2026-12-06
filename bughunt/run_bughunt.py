"""Bug hunt: does the test suite actually catch bugs?

LoanPath has 15 realistic defects behind flags (app/loanpath/bugs.py). This script runs the whole
pytest suite once with no bugs (it must be green), then once per bug with LOANPATH_BUGS=<flag>, and
records which tests failed. A bug counts as caught when at least one test fails because of it.

    python bughunt/run_bughunt.py                         # all 15 bugs (about 25 minutes on a laptop)
    python bughunt/run_bughunt.py --bugs emi_rounding idor_loan_read
    python bughunt/run_bughunt.py --workers 6

Writes bughunt/RESULTS.md (readable matrix) and bughunt/results.json.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "bughunt"
WORK = OUT / ".runs"
LAYER_NAMES = {
    "api": "API",
    "db": "DB",
    "soap": "SOAP",
    "security": "Security",
    "ui": "UI",
    "contract": "Contract",
    "a11y": "Accessibility",
    "bdd": "BDD",
    "unit": "Unit",
}


def bug_catalog() -> dict[str, str]:
    env = {**os.environ, "LOANPATH_BUGS": ""}
    code = "import json, loanpath.bugs as b; print(json.dumps(b.CATALOG))"
    return json.loads(subprocess.check_output([sys.executable, "-c", code], env=env, cwd=ROOT, text=True))


def run_suite(label: str, bug: str, workers: str) -> tuple[dict[str, str], float]:
    """Run parallel + serial parts; return {test id: outcome} and the duration in seconds."""
    results: dict[str, str] = {}
    started = time.monotonic()
    for part, args in (("parallel", ["-m", "not serial", "-n", workers]), ("serial", ["-m", "serial"])):
        results.update(run_pytest(f"{label}-{part}", bug, args))
    return results, time.monotonic() - started


def run_pytest(label: str, bug: str, args: list[str]) -> dict[str, str]:
    env = {**os.environ, "LOANPATH_BUGS": bug, "PYTHONIOENCODING": "utf-8"}
    junit = WORK / f"{label}.xml"
    command = [
        sys.executable,
        "-m",
        "pytest",
        *args,
        "-q",
        "-p",
        "no:cacheprovider",
        f"--junitxml={junit}",
        f"--alluredir={WORK / 'allure'}",
        "--clean-alluredir",
    ]
    subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return read_junit(junit)


def node_id(test_id: str) -> str:
    """JUnit 'tests.api.test_emi::test_x[a]' -> pytest node id 'tests/api/test_emi.py::test_x[a]'."""
    module, name = test_id.split("::", 1)
    return f"{module.replace('.', '/')}.py::{name}"


def collected_node_ids() -> set[str]:
    command = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    output = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False).stdout
    return {line.strip() for line in output.splitlines() if "::" in line}


def runnable(test_id: str, collected: set[str]) -> str | None:
    """Sub-tests (Schemathesis reports one per API operation, e.g. 'test_x[GET /api/emi]') can't be
    selected on their own, so they are re-run through their parent test."""
    candidate = node_id(test_id)
    if candidate in collected:
        return candidate
    parent = candidate.rsplit("[", 1)[0]
    return parent if parent in collected else None


def confirm(bug: str, failed: list[str], collected: set[str]) -> tuple[list[str], list[str]]:
    """Re-run the failures with NO bug. A test only counts as catching the bug if it passes now;
    tests that fail again are environmental noise (a slow or sleeping machine), not detections."""
    if not failed:
        return [], []
    targets = sorted({node for test in failed if (node := runnable(test, collected))})
    outcomes = run_pytest(f"{bug}-confirm", "", targets)
    if "<suite did not run>" in outcomes:
        raise RuntimeError(f"The confirmation run for '{bug}' produced no results. Targets: {targets}")
    noise = sorted(test for test in failed if outcomes.get(test) != "passed")
    return sorted(set(failed) - set(noise)), noise


def read_junit(path: Path) -> dict[str, str]:
    if not path.exists():
        return {"<suite did not run>": "error"}
    outcomes: dict[str, str] = {}
    for case in ET.parse(path).iter("testcase"):
        test_id = f"{case.get('classname')}::{case.get('name')}"
        if case.find("failure") is not None or case.find("error") is not None:
            outcomes[test_id] = "failed"
        elif outcomes.get(test_id) == "failed":
            continue  # sub-tests report several entries; one failure fails the test
        elif case.find("skipped") is not None:
            outcomes[test_id] = "skipped"
        else:
            outcomes[test_id] = "passed"
    return outcomes


def layer_of(test_id: str) -> str:
    parts = test_id.split(".")
    return LAYER_NAMES.get(parts[1], parts[1]) if len(parts) > 1 and parts[0] == "tests" else "?"


def write_report(rows: list[dict], baseline_total: int, baseline_seconds: float) -> None:
    caught = sum(1 for row in rows if row["caught"])
    discarded = sum(len(row["noise"]) for row in rows)
    lines = [
        "# Bug hunt results",
        "",
        f"Generated by `bughunt/run_bughunt.py` on {datetime.now(UTC):%Y-%m-%d %H:%M} UTC.",
        "",
        f"**The suite caught {caught} of {len(rows)} injected bugs.** Baseline (no bugs): {baseline_total} tests, "
        f"all passing, {baseline_seconds:.0f} s per run (Chromium).",
        "",
        "A test counts as catching a bug only if it fails with the bug switched on **and** passes again when the",
        "same test is re-run without the bug. Failures that repeat without the bug are environmental noise and",
        f"are discarded ({discarded} in this run).",
        "",
        "| # | Bug flag | What the bug does | Caught | Tests that caught it | Layers |",
        "|---|---|---|---|---|---|",
    ]
    for number, row in enumerate(rows, start=1):
        layers = ", ".join(f"{layer} ({count})" for layer, count in row["layers"].items()) or "-"
        lines.append(
            f"| {number} | `{row['bug']}` | {row['description']} | {'yes' if row['caught'] else '**NO**'} "
            f"| {len(row['failed'])} | {layers} |"
        )
    lines += ["", "## Tests that caught each bug", ""]
    for row in rows:
        lines.append(f"### `{row['bug']}`")
        lines += [f"- `{test}`" for test in row["failed"][:15]] or ["- (none)"]
        if len(row["failed"]) > 15:
            lines.append(f"- ... and {len(row['failed']) - 15} more")
        if row["noise"]:
            lines.append(f"- *{len(row['noise'])} failure(s) also failed without the bug: discarded as environmental*")
        lines.append("")
    (OUT / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT / "results.json").write_text(
        json.dumps({"baseline_tests": baseline_total, "bugs": rows}, indent=2), encoding="utf-8"
    )


def main() -> int:
    catalog = bug_catalog()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bugs", nargs="+", choices=sorted(catalog), default=list(catalog))
    parser.add_argument("--workers", default="8")
    args = parser.parse_args()

    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    collected = collected_node_ids()
    print("Baseline run (no bugs)...", flush=True)
    baseline, baseline_seconds = run_suite("baseline", "", args.workers)
    broken = sorted(test for test, outcome in baseline.items() if outcome == "failed")
    if broken:
        print(f"Baseline is not green ({len(broken)} failing), fix these first:\n  " + "\n  ".join(broken))
        return 2
    print(f"  {len(baseline)} tests, all green, {baseline_seconds:.0f} s", flush=True)

    rows = []
    for bug in args.bugs:
        print(f"Bug '{bug}'...", end=" ", flush=True)
        outcomes, seconds = run_suite(bug, bug, args.workers)
        failed = sorted(test for test, outcome in outcomes.items() if outcome == "failed")
        caught_by, noise = confirm(bug, failed, collected)
        layers: dict[str, int] = defaultdict(int)
        for test in caught_by:
            layers[layer_of(test)] += 1
        slow = seconds > 3 * baseline_seconds
        rows.append(
            {
                "bug": bug,
                "description": catalog[bug],
                "caught": bool(caught_by),
                "failed": caught_by,
                "noise": noise,
                "slow_run": slow,
                "layers": dict(sorted(layers.items(), key=lambda item: -item[1])),
                "seconds": round(seconds),
            }
        )
        note = f", {len(noise)} environmental failures discarded" if noise else ""
        note += ", run was unusually slow" if slow else ""
        print(f"{'caught' if caught_by else 'MISSED'} by {len(caught_by)} tests ({seconds:.0f} s{note})", flush=True)
        write_report(rows, len(baseline), baseline_seconds)  # keep partial results if interrupted

    shutil.rmtree(WORK, ignore_errors=True)
    caught = sum(1 for row in rows if row["caught"])
    print(f"\nCaught {caught} of {len(rows)} bugs. Details: bughunt/RESULTS.md")
    return 0 if caught == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
