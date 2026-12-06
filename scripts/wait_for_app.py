"""Wait until LoanPath answers /health (used by CI before Robot, Newman and Locust).

Usage: python scripts/wait_for_app.py http://127.0.0.1:8000 [timeout_seconds]
"""

from __future__ import annotations

import sys
import time

import requests


def main() -> int:
    url = sys.argv[1].rstrip("/") + "/health"
    deadline = time.monotonic() + (float(sys.argv[2]) if len(sys.argv) > 2 else 60)
    while time.monotonic() < deadline:
        try:
            if requests.get(url, timeout=2).status_code == 200:
                print(f"LoanPath is up: {url}")
                return 0
        except requests.RequestException:
            pass
        time.sleep(0.5)
    print(f"LoanPath did not answer {url} in time", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
