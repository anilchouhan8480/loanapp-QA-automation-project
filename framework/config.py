"""Test settings: config/environments.toml, overridden by environment variables."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config" / "environments.toml"


@dataclass(frozen=True)
class Settings:
    env: str
    base_url: str  # empty: the test run starts its own app
    database_url: str  # empty: DB checks are skipped
    officer_email: str
    officer_password: str
    manager_email: str
    manager_password: str
    timeout: float
    credit_check_timeout: float


def load(env: str | None = None) -> Settings:
    env = env or os.environ.get("TEST_ENV", "local")
    data = tomllib.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    if env not in data or env == "defaults":
        choices = ", ".join(name for name in data if name != "defaults")
        raise ValueError(f"Unknown test environment '{env}'. Choose one of: {choices}")
    section = {**data.get("defaults", {}), **data[env]}
    return Settings(
        env=env,
        base_url=os.environ.get("LOANPATH_BASE_URL", section["base_url"]).rstrip("/"),
        database_url=os.environ.get("LOANPATH_TEST_DB_URL", section["database_url"]),
        officer_email=section["officer_email"],
        officer_password=os.environ.get("LOANPATH_OFFICER_PASSWORD", section["officer_password"]),
        manager_email=section["manager_email"],
        manager_password=os.environ.get("LOANPATH_MANAGER_PASSWORD", section["manager_password"]),
        timeout=float(section["timeout_seconds"]),
        credit_check_timeout=float(section["credit_check_timeout_seconds"]),
    )
