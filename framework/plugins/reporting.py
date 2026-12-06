"""Reporting extras: layer markers from the folder name, Allure suites, environment and categories."""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path

import allure
import pytest

LAYERS = {
    "unit": "Unit (framework)",
    "api": "API",
    "db": "Database",
    "soap": "SOAP",
    "security": "Security",
    "ui": "UI",
    "contract": "Contract",
    "a11y": "Accessibility",
    "bdd": "BDD",
}

# Allure "Categories": an AssertionError means the product misbehaved; anything else means the test broke.
CATEGORIES = [
    {"name": "Product defects", "matchedStatuses": ["failed"]},
    {"name": "Test or environment problems", "matchedStatuses": ["broken"]},
    {"name": "Ignored", "matchedStatuses": ["skipped"]},
]


@pytest.hookimpl(tryfirst=True)  # before pytest's own -m filtering, which needs these markers
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    tests_dir = Path(config.rootpath) / "tests"
    for item in items:
        try:
            layer = item.path.relative_to(tests_dir).parts[0]
        except ValueError:
            continue
        if layer in LAYERS:
            item.add_marker(getattr(pytest.mark, layer))
            item.add_marker(allure.parent_suite(LAYERS[layer]))


def pytest_sessionfinish(session: pytest.Session) -> None:
    config = session.config
    alluredir = config.getoption("allure_report_dir", None)
    if hasattr(config, "workerinput") or not alluredir:
        return
    results = Path(alluredir)
    results.mkdir(parents=True, exist_ok=True)
    browsers = config.getoption("browser", None) or ["chromium"]
    database_url = os.environ.get("LOANPATH_TEST_DB_URL", "")
    environment = {
        "App.URL": os.environ.get("LOANPATH_BASE_URL", "n/a"),
        "Database": database_url.split("://")[0].split("+")[0] if database_url else "n/a",
        "Browsers": ",".join(browsers),
        "Python": platform.python_version(),
        "OS": f"{platform.system()} {platform.release()}",
        "Bug.Flags": os.environ.get("LOANPATH_BUGS") or "none",
    }
    (results / "environment.properties").write_text(
        "\n".join(f"{key}={value}" for key, value in environment.items()), encoding="utf-8"
    )
    (results / "categories.json").write_text(json.dumps(CATEGORIES, indent=2), encoding="utf-8")
