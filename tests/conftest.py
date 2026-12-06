"""Shared fixtures: API clients per role, fresh customers, database access."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date

import pytest

from framework.api.loanpath import LoanPathApi
from framework.config import Settings
from framework.db import Database
from framework.workflows import Customer, register_customer


@pytest.fixture(scope="session")
def anon_api(settings: Settings) -> LoanPathApi:
    return LoanPathApi(settings.base_url, timeout=settings.timeout)


@pytest.fixture(scope="session")
def server_today(anon_api: LoanPathApi) -> date:
    """The app's date (UTC). Age boundaries are computed from it, not from this machine's clock."""
    return date.fromisoformat(anon_api.health().json()["server_date"])


@pytest.fixture(scope="session")
def officer_api(anon_api: LoanPathApi, settings: Settings) -> LoanPathApi:
    return anon_api.signed_in_as(settings.officer_email, settings.officer_password)


@pytest.fixture(scope="session")
def manager_api(anon_api: LoanPathApi, settings: Settings) -> LoanPathApi:
    return anon_api.signed_in_as(settings.manager_email, settings.manager_password)


@pytest.fixture
def make_customer(settings: Settings, server_today: date) -> Callable[..., Customer]:
    """Factory: make_customer(date_of_birth="1990-01-01") registers a brand-new customer and signs in."""

    def _make(**overrides) -> Customer:
        return register_customer(settings.base_url, server_today, timeout=settings.timeout, **overrides)

    return _make


@pytest.fixture
def customer(make_customer: Callable[..., Customer]) -> Customer:
    return make_customer()


@pytest.fixture
def customer_api(customer: Customer) -> LoanPathApi:
    return customer.api


@pytest.fixture
def credit_check_timeout(settings: Settings) -> float:
    return settings.credit_check_timeout


@pytest.fixture(scope="session")
def db(settings: Settings) -> Iterator[Database]:
    if not settings.database_url:
        pytest.skip("No database access for this environment (set LOANPATH_TEST_DB_URL)")
    database = Database(settings.database_url)
    yield database
    database.dispose()
