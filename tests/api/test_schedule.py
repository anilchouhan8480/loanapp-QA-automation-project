"""Repayment schedule (US-10), compared row by row with the independent oracle."""

from __future__ import annotations

from datetime import datetime

import allure
import pytest

from framework import oracles, workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.money import paise_to_rupees, to_decimal

pytestmark = [allure.feature("Repayment schedule"), pytest.mark.story("US-10")]


@pytest.mark.parametrize(
    ("product", "amount", "tenure"),
    [
        pytest.param("PERSONAL", 10_000, 6, id="personal-shortest"),
        pytest.param("PERSONAL", 300_000, 36, id="personal-3-years"),
        pytest.param("VEHICLE", 1_500_000, 84, id="vehicle-largest"),
        pytest.param("EDUCATION", 1_000_000, 120, id="education-longest"),
    ],
)
def test_schedule_matches_the_oracle_row_by_row(
    customer_api, officer_api, manager_api, credit_check_timeout, product, amount, tenure
):
    loan = workflows.approved(
        customer_api,
        officer_api,
        manager_api,
        timeout=credit_check_timeout,
        product=product,
        amount=amount,
        tenure_months=tenure,
    )

    schedule = expect_status(customer_api.schedule(loan["id"]), 200).json()

    assert_schema(schedule, "schedule")
    approved_on = datetime.fromisoformat(loan["decided_at"].replace("Z", "+00:00")).date()
    expected = oracles.schedule(amount * 100, oracles.PRODUCT_RATES[product], tenure, start=approved_on)
    actual_rows = [
        (
            row["number"],
            row["due_date"],
            to_decimal(row["payment"]),
            to_decimal(row["principal"]),
            to_decimal(row["interest"]),
            to_decimal(row["balance"]),
        )
        for row in schedule["installments"]
    ]
    expected_rows = [
        (
            row.number,
            row.due_date.isoformat(),
            paise_to_rupees(row.payment),
            paise_to_rupees(row.principal),
            paise_to_rupees(row.interest),
            paise_to_rupees(row.balance),
        )
        for row in expected
    ]
    assert len(actual_rows) == tenure
    assert actual_rows == expected_rows


def test_schedule_totals_add_up(customer_api, officer_api, manager_api, credit_check_timeout):
    loan = workflows.approved(customer_api, officer_api, manager_api, timeout=credit_check_timeout)

    schedule = expect_status(customer_api.schedule(loan["id"]), 200).json()

    rows = schedule["installments"]
    assert sum(to_decimal(row["principal"]) for row in rows) == to_decimal(loan["amount"])
    assert sum(to_decimal(row["payment"]) for row in rows) == to_decimal(schedule["total_payment"])
    assert to_decimal(schedule["total_interest"]) == to_decimal(schedule["total_payment"]) - to_decimal(loan["amount"])
    assert to_decimal(rows[-1]["balance"]) == 0


def test_no_schedule_before_approval(customer_api, credit_check_timeout):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)

    response = expect_status(customer_api.schedule(loan["id"]), 404)

    assert response.json()["error"]["code"] == "NO_SCHEDULE"
