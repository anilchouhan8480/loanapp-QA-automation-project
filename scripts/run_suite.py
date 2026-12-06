"""Run the whole pytest suite the way CI does: parallel first, then the serial (global-KPI) tests.

python scripts/run_suite.py                                  # every layer, Chromium
python scripts/run_suite.py --browsers chromium firefox webkit
python scripts/run_suite.py --report                         # then build reports/allure-report (needs Java + Node)
python scripts/run_suite.py -m "api and smoke"               # any pytest marker expression
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "reports" / "allure-results"


def pytest(*args: str) -> int:
    command = [sys.executable, "-m", "pytest", *args]
    print("\n$ " + " ".join(command), flush=True)
    return subprocess.call(command, cwd=ROOT)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--browsers", nargs="+", default=["chromium"], choices=["chromium", "firefox", "webkit"])
    parser.add_argument("--workers", default="auto", help="pytest-xdist workers for the parallel part")
    parser.add_argument("-m", dest="markers", default="", help="extra marker expression, e.g. 'api and smoke'")
    parser.add_argument("--report", action="store_true", help="build the Allure HTML report afterwards")
    args = parser.parse_args()

    browsers = [arg for browser in args.browsers for arg in ("--browser", browser)]
    scope = f"({args.markers}) and " if args.markers else ""
    shutil.rmtree(RESULTS, ignore_errors=True)
    for previous in ("traceability-results.json", "traceability.md"):  # start the story report from scratch
        (ROOT / "reports" / previous).unlink(missing_ok=True)
    parallel = pytest("-m", f"{scope}not serial", "-n", args.workers, *browsers)
    serial = pytest("-m", f"{scope}serial", *browsers)
    exit_code = parallel if parallel not in (0, 5) else serial  # 5 = nothing selected
    if exit_code == 5:
        exit_code = 0

    if args.report:
        npx = shutil.which("npx")
        if not npx:
            print("npx not found: install Node.js to build the Allure report", file=sys.stderr)
            return exit_code or 1
        subprocess.call(
            [
                npx,
                "--yes",
                "allure-commandline@2.46.2",
                "generate",
                str(RESULTS),
                "--clean",
                "-o",
                str(ROOT / "reports" / "allure-report"),
            ],
            cwd=ROOT,
        )
        print(
            "Allure report: reports/allure-report/index.html (open with: npx allure-commandline open "
            "reports/allure-report)"
        )
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
