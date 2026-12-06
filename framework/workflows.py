"""Arrange-phase helpers: put a loan into any state through the public API, the way a user would.

No database shortcuts, so every arrangement also exercises the real workflow.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from framework.api.client import expect_status
from framework.api.loanpath import LoanPathApi
from framework.data import factories, files
from framework.waits import wait_until


@dataclass
class Customer:
    id: int
    email: str
    password: str
    full_name: str
    date_of_birth: date
    api: LoanPathApi


def register_customer(base_url: str, today: date, *, timeout: float = 10, **overrides) -> Customer:
    anonymous = LoanPathApi(base_url, timeout=timeout)
    profile = factories.customer_profile(today, **overrides)
    body = expect_status(anonymous.register(profile), 201).json()
    return Customer(
        id=body["id"],
        email=profile["email"],
        password=profile["password"],
        full_name=body["full_name"],
        date_of_birth=date.fromisoformat(profile["date_of_birth"]),
        api=anonymous.signed_in_as(profile["email"], profile["password"]),
    )


def create_draft(api: LoanPathApi, **overrides) -> dict:
    return expect_status(api.create_loan(factories.loan_request(**overrides)), 201).json()


def upload_pan_card(api: LoanPathApi, loan_id: int) -> dict:
    return expect_status(api.upload_document(loan_id, "PAN_CARD", files.pdf(), "pan-card.pdf"), 201).json()


def submitted(api: LoanPathApi, **overrides) -> dict:
    loan = create_draft(api, **overrides)
    upload_pan_card(api, loan["id"])
    return expect_status(api.submit(loan["id"]), 202).json()


def wait_for_status(api: LoanPathApi, loan_id: int, *statuses: str, timeout: float = 15) -> str:
    def current_status():
        status = expect_status(api.loan_status(loan_id), 200).json()["status"]
        return status if status in statuses else None

    return wait_until(
        current_status, timeout=timeout, interval=0.25, message=f"loan {loan_id} to reach {' or '.join(statuses)}"
    )


def after_credit_check(api: LoanPathApi, *, timeout: float = 15, **overrides) -> dict:
    loan = submitted(api, **overrides)
    wait_for_status(api, loan["id"], "UNDER_REVIEW", "REJECTED", timeout=timeout)
    return expect_status(api.get_loan(loan["id"]), 200).json()


def under_review(api: LoanPathApi, *, timeout: float = 15, **overrides) -> dict:
    loan = after_credit_check(api, timeout=timeout, **overrides)
    assert loan["status"] == "UNDER_REVIEW", f"Expected UNDER_REVIEW after the credit check, got {loan['status']}"
    return loan


def pending_approval(api: LoanPathApi, officer: LoanPathApi, *, timeout: float = 15, **overrides) -> dict:
    loan = under_review(api, timeout=timeout, **overrides)
    return expect_status(officer.act(loan["id"], "recommend", "Documents verified."), 200).json()


def approved(api: LoanPathApi, officer: LoanPathApi, manager: LoanPathApi, *, timeout: float = 15, **overrides) -> dict:
    loan = pending_approval(api, officer, timeout=timeout, **overrides)
    return expect_status(manager.act(loan["id"], "approve", "Approved."), 200).json()
