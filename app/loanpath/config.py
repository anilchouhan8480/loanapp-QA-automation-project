"""Runtime settings, read once from LOANPATH_* environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret_key: str
    bugs: frozenset[str]
    credit_check_delay: float
    token_minutes: int
    password_iterations: int


def load_settings() -> Settings:
    bugs = os.environ.get("LOANPATH_BUGS", "")
    return Settings(
        database_url=os.environ.get("LOANPATH_DATABASE_URL", "sqlite:///./loanpath.db"),
        # Development default only; deployments set LOANPATH_SECRET_KEY.
        secret_key=os.environ.get("LOANPATH_SECRET_KEY", "loanpath-dev-only-secret-key-change-me-0001"),
        bugs=frozenset(b.strip() for b in bugs.split(",") if b.strip()),
        credit_check_delay=float(os.environ.get("LOANPATH_CREDIT_CHECK_DELAY", "1.5")),
        token_minutes=int(os.environ.get("LOANPATH_TOKEN_MINUTES", "60")),
        # OWASP 2023 value for PBKDF2-SHA256. Test runs may lower it to keep thousands of logins fast.
        password_iterations=int(os.environ.get("LOANPATH_PASSWORD_ITERATIONS", "600000")),
    )


settings = load_settings()
