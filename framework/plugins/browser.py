"""Browser fixtures for Playwright tests.

* Pages open already signed in: the token comes from the API and is set as the session cookie,
  which is much faster (and less flaky) than typing into the login form in every test.
* Each user gets their own browser context, so a test can drive customer, officer and manager at once.
* On failure every open page is screenshotted into the Allure report.
"""

from __future__ import annotations

import contextlib

import allure
import pytest
from playwright.sync_api import Page, expect

from framework.api.loanpath import LoanPathApi
from framework.config import Settings

expect.set_options(timeout=10_000)


class Sessions:
    def __init__(self, new_context, base_url: str, timeout: float) -> None:
        self._new_context = new_context
        self._base_url = base_url
        self._timeout = timeout
        self.pages: list[Page] = []

    def page_for(self, email: str, password: str) -> Page:
        token = LoanPathApi(self._base_url, timeout=self._timeout).token_for(email, password)
        context = self._new_context()
        context.add_cookies([{"name": "lp_session", "value": token, "url": self._base_url}])
        page = context.new_page()
        self.pages.append(page)
        return page


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict) -> dict:
    # base_url is already in Playwright's defaults (the server plugin publishes it via --base-url).
    return {**browser_context_args, "viewport": {"width": 1280, "height": 900}, "locale": "en-IN"}


@pytest.fixture
def sessions(new_context, settings: Settings) -> Sessions:
    return Sessions(new_context, settings.base_url, settings.timeout)


@pytest.fixture
def customer_page(sessions: Sessions, customer) -> Page:
    return sessions.page_for(customer.email, customer.password)


@pytest.fixture
def officer_page(sessions: Sessions, settings: Settings) -> Page:
    return sessions.page_for(settings.officer_email, settings.officer_password)


@pytest.fixture
def manager_page(sessions: Sessions, settings: Settings) -> Page:
    return sessions.page_for(settings.manager_email, settings.manager_password)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call):
    report = yield
    if report.when == "call" and report.failed and hasattr(item, "funcargs"):
        pages = [value for value in item.funcargs.values() if isinstance(value, Page)]
        opened = item.funcargs.get("sessions")
        if isinstance(opened, Sessions):
            pages += [page for page in opened.pages if page not in pages]
        for number, page in enumerate(pages, start=1):
            with contextlib.suppress(Exception):  # a closed page must not hide the real failure
                allure.attach(
                    page.screenshot(full_page=True),
                    name=f"page {number}: {page.url}",
                    attachment_type=allure.attachment_type.PNG,
                )
    return report
