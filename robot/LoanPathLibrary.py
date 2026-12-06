"""Robot Framework keyword library for LoanPath.

The keywords reuse the pytest framework (API client, data factories, EMI oracle), so the
keyword-driven suite and the pytest suites can never drift apart in how they talk to the app.
"""

from __future__ import annotations

import os
from datetime import date

from playwright.sync_api import sync_playwright
from robot.api import logger
from robot.api.deco import keyword, library
from robot.libraries.BuiltIn import BuiltIn

from framework import config, oracles, workflows
from framework.api.client import expect_status
from framework.api.loanpath import LoanPathApi
from framework.data import factories
from framework.money import paise_to_rupees, to_decimal
from framework.server import LoanPathServer
from framework.waits import wait_until


@library(scope="SUITE", auto_keywords=False)
class LoanPathLibrary:
    def __init__(self) -> None:
        self._server: LoanPathServer | None = None
        self._settings: config.Settings | None = None
        self._customer: workflows.Customer | None = None
        self._loan: dict | None = None
        self._response = None

    # ---------------------------------------------------------------- setup

    @keyword("Start LoanPath If Needed")
    def start(self) -> None:
        if not config.load().base_url:
            self._server = LoanPathServer().start()
            os.environ["LOANPATH_BASE_URL"] = self._server.base_url
        self._settings = config.load()
        logger.info(f"Testing LoanPath at {self._settings.base_url}")

    @keyword("Stop LoanPath")
    def stop(self) -> None:
        if self._server:
            self._server.stop()

    @property
    def _anonymous(self) -> LoanPathApi:
        return LoanPathApi(self._settings.base_url, timeout=self._settings.timeout)

    def _staff(self, role: str) -> LoanPathApi:
        email, password = {
            "officer": (self._settings.officer_email, self._settings.officer_password),
            "manager": (self._settings.manager_email, self._settings.manager_password),
        }[role]
        return self._anonymous.signed_in_as(email, password)

    @property
    def _today(self) -> date:
        return date.fromisoformat(self._anonymous.health().json()["server_date"])

    # ---------------------------------------------------------------- calculator

    @keyword("EMI For ${product} Loan Of ${amount} Over ${months} Months Should Be ${expected}")
    def emi_should_be(self, product: str, amount: str, months: str, expected: str) -> None:
        body = expect_status(self._anonymous.emi(product, amount, months), 200).json()
        oracle = paise_to_rupees(oracles.emi_paise(int(amount) * 100, oracles.PRODUCT_RATES[product], int(months)))
        if to_decimal(body["emi"]) != to_decimal(expected) or oracle != to_decimal(expected):
            raise AssertionError(f"EMI was {body['emi']}, expected {expected} (independent oracle: {oracle})")

    # ---------------------------------------------------------------- customer

    @keyword("A Registered Customer Aged ${age:\\d+}")
    def registered_customer(self, age: str) -> None:
        birth = factories.birth_date_for_age(int(age), self._today)
        self._customer = workflows.register_customer(
            self._settings.base_url, self._today, timeout=self._settings.timeout, date_of_birth=birth.isoformat()
        )
        logger.info(f"Registered {self._customer.email}")

    @keyword("A Customer Whose Age Is ${age:\\d+} With Next Birthday ${when}")
    def customer_with_birthday(self, age: str, when: str) -> None:
        days = 1 if when.lower() == "tomorrow" else None
        birth = factories.birth_date_for_age(int(age), self._today, birthday_in_days=days)
        self._customer = workflows.register_customer(
            self._settings.base_url, self._today, timeout=self._settings.timeout, date_of_birth=birth.isoformat()
        )

    @keyword("The Customer Applies For A ${product:[A-Z]+} Loan Of ${amount:\\d+} Over ${months:\\d+} Months")
    def apply(self, product: str, amount: str, months: str) -> None:
        self._apply(product, amount, months, 780)

    @keyword(
        "The Customer Applies For A ${product:[A-Z]+} Loan Of ${amount:\\d+} Over ${months:\\d+} Months "
        "With Credit Score ${score:\\d+}"
    )
    def apply_with_score(self, product: str, amount: str, months: str, score: str) -> None:
        self._apply(product, amount, months, int(score))

    def _apply(self, product: str, amount: str, months: str, score: int) -> None:
        self._loan = workflows.create_draft(
            self._customer.api,
            product=product,
            amount=int(amount),
            tenure_months=int(months),
            pan=factories.pan_with_score(score),
        )
        logger.info(f"Draft {self._loan['reference']} created")

    @keyword("The Customer Uploads A PAN Card And Submits")
    def upload_and_submit(self) -> None:
        workflows.upload_pan_card(self._customer.api, self._loan["id"])
        self._response = self._customer.api.submit(self._loan["id"])

    @keyword("The Submission Should Be Accepted")
    def submission_accepted(self) -> None:
        expect_status(self._response, 202)

    @keyword("The Submission Should Be Refused Because ${reason}")
    def submission_refused(self, reason: str) -> None:
        reasons = expect_status(self._response, 422).json()["error"].get("reasons", [])
        if reasons != [reason]:
            raise AssertionError(f"Expected reasons [{reason}], got {reasons}")

    @keyword("The Application Status Becomes ${status}")
    def status_becomes(self, status: str) -> None:
        expect_status(self._response, 202)
        workflows.wait_for_status(
            self._customer.api, self._loan["id"], status, timeout=self._settings.credit_check_timeout
        )

    @keyword("The Application Status Should Be ${status}")
    def status_should_be(self, status: str) -> None:
        actual = self._customer.api.get_loan(self._loan["id"]).json()["status"]
        if actual != status:
            raise AssertionError(f"Status is {actual}, expected {status}")

    # ---------------------------------------------------------------- staff

    @keyword("The Loan Officer Recommends The Application")
    def officer_recommends(self) -> None:
        expect_status(self._staff("officer").act(self._loan["id"], "recommend", "Verified by Robot."), 200)

    @keyword("The Branch Manager Approves The Application")
    def manager_approves(self) -> None:
        expect_status(self._staff("manager").act(self._loan["id"], "approve", "Approved by Robot."), 200)

    @keyword("The Loan Officer Tries To Approve The Application")
    def officer_tries_to_approve(self) -> None:
        self._response = self._staff("officer").act(self._loan["id"], "approve")

    @keyword("The Request Should Be Refused With HTTP ${status}")
    def refused_with(self, status: str) -> None:
        expect_status(self._response, int(status))

    @keyword("The Repayment Schedule Should Have ${count} Installments And End At Zero")
    def schedule_should_have(self, count: str) -> None:
        rows = expect_status(self._customer.api.schedule(self._loan["id"]), 200).json()["installments"]
        if len(rows) != int(count) or rows[-1]["balance"] != 0:
            raise AssertionError(f"{len(rows)} installments, last balance {rows[-1]['balance']}")

    # ---------------------------------------------------------------- browser

    @keyword("The Customer Should See Status ${label} In The Browser")
    def status_in_browser(self, label: str) -> None:
        """Opens the loan page in headless Chromium, signed in with the customer's session cookie."""
        token = self._anonymous.token_for(self._customer.email, self._customer.password)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(base_url=self._settings.base_url)
            context.add_cookies([{"name": "lp_session", "value": token, "url": self._settings.base_url}])
            page = context.new_page()
            page.goto(f"/loans/{self._loan['id']}")
            badge = page.get_by_test_id("loan-status")
            wait_until(lambda: badge.inner_text().strip() == label, timeout=10, message=f"status badge '{label}'")
            screenshot = os.path.join(BuiltIn().get_variable_value("${OUTPUT DIR}"), "loan-page.png")
            page.screenshot(path=screenshot, full_page=True)
            logger.info('<img src="loan-page.png" width="800">', html=True)
            browser.close()
