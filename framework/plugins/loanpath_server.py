"""Starts one LoanPath instance per test run and shares it with every pytest-xdist worker.

* LOANPATH_BASE_URL set: test that running instance instead (shared environments).
* Otherwise the controller process starts the app on a free port with a fresh database before the
  workers spawn; workers inherit LOANPATH_BASE_URL / LOANPATH_TEST_DB_URL through the environment.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from framework import config as framework_config
from framework.server import LoanPathServer

_SERVER_KEY = pytest.StashKey[LoanPathServer]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.getgroup("loanpath").addoption(
        "--env", action="store", default=None, help="Section of config/environments.toml (default: TEST_ENV or local)"
    )


def _only_unit_tests(config: pytest.Config) -> bool:
    paths = [Path(arg.split("::")[0]).as_posix() for arg in config.args]
    return bool(paths) and all("tests/unit" in path for path in paths)


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("--env"):
        os.environ["TEST_ENV"] = config.getoption("--env")
    cli_url = getattr(config.option, "base_url", None)
    if cli_url and not os.environ.get("LOANPATH_BASE_URL"):
        os.environ["LOANPATH_BASE_URL"] = cli_url.rstrip("/")  # pytest --base-url https://... tests that app
    is_worker = hasattr(config, "workerinput")
    if not (is_worker or config.option.collectonly or _only_unit_tests(config)):
        settings = framework_config.load()
        if not settings.base_url:
            server = LoanPathServer(database_url=settings.database_url).start()
            config.stash[_SERVER_KEY] = server
            os.environ["LOANPATH_BASE_URL"] = server.base_url
            os.environ["LOANPATH_TEST_DB_URL"] = server.database_url
    # Playwright's base_url fixture reads this option, so page.goto("/login") works everywhere.
    if os.environ.get("LOANPATH_BASE_URL") and hasattr(config.option, "base_url"):
        config.option.base_url = os.environ["LOANPATH_BASE_URL"]


def pytest_report_header(config: pytest.Config) -> list[str]:
    server = config.stash.get(_SERVER_KEY, None)
    if server:
        database = server.database_url.split("://")[0]
        return [
            f"LoanPath under test: {server.base_url} (started by this run, {database}; "
            f"its log is saved to reports/server.log)"
        ]
    url = os.environ.get("LOANPATH_BASE_URL")
    return [f"LoanPath under test: {url}"] if url else []


def pytest_unconfigure(config: pytest.Config) -> None:
    server = config.stash.get(_SERVER_KEY, None)
    if server:
        server.stop(save_log_to=Path(config.rootpath) / "reports" / "server.log")


@pytest.fixture(scope="session")
def settings() -> framework_config.Settings:
    settings = framework_config.load()
    if not settings.base_url:
        pytest.fail("No app to test: LOANPATH_BASE_URL is not set and no server was started.")
    return settings
