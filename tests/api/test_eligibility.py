"""Submission rules (US-06): required documents and eligibility boundaries."""

from __future__ import annotations

import allure
import pytest

from framework import oracles, workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.data import factories, files

pytestmark = [allure.feature("Eligibility"), pytest.mark.story("US-06")]


def _submit_draft(api, **loan):
    """Create a draft with a PAN card and submit it. Returns (draft, submit response)."""
    draft = workflows.create_draft(api, **loan)
    workflows.upload_pan_card(api, draft["id"])
    return draft, api.submit(draft["id"])


def test_pan_card_is_required_before_submitting(customer_api):
    loan = workflows.create_draft(customer_api)
    expect_status(customer_api.upload_document(loan["id"], "INCOME_PROOF", files.pdf()), 201)

    refused = expect_status(customer_api.submit(loan["id"]), 422).json()
    workflows.upload_pan_card(customer_api, loan["id"])
    accepted = expect_status(customer_api.submit(loan["id"]), 202).json()

    assert refused["error"]["code"] == "MISSING_DOCUMENT"
    assert accepted["status"] == "SUBMITTED"


@pytest.mark.parametrize(
    ("age", "birthday_in_days", "eligible"),
    [
        pytest.param(20, 1, False, id="turns-21-tomorrow"),
        pytest.param(21, None, True, id="turned-21-today"),
        pytest.param(60, 1, True, id="turns-61-tomorrow"),
        pytest.param(61, None, False, id="turned-61-today"),
    ],
)
def test_applicant_must_be_21_to_60_on_the_servers_date(make_customer, server_today, age, birthday_in_days, eligible):
    birth = factories.birth_date_for_age(age, server_today, birthday_in_days=birthday_in_days)
    customer = make_customer(date_of_birth=birth.isoformat())

    _, response = _submit_draft(customer.api)

    if eligible:
        expect_status(response, 202)
    else:
        body = expect_status(response, 422).json()
        assert_schema(body, "error")
        assert body["error"]["reasons"] == ["AGE_OUT_OF_RANGE"]


@pytest.mark.parametrize(
    ("employment", "income", "eligible"),
    [
        pytest.param("SALARIED", 24_999, False, id="salaried-1-rupee-below"),
        pytest.param("SALARIED", 25_000, True, id="salaried-at-minimum"),
        pytest.param("SELF_EMPLOYED", 39_999, False, id="self-employed-1-rupee-below"),
        pytest.param("SELF_EMPLOYED", 40_000, True, id="self-employed-at-minimum"),
    ],
)
def test_minimum_income_depends_on_employment_type(customer_api, employment, income, eligible):
    _, response = _submit_draft(
        customer_api, amount=10_000, tenure_months=12, monthly_income=income, employment_type=employment
    )

    if eligible:
        expect_status(response, 202)
    else:
        assert expect_status(response, 422).json()["error"]["reasons"] == ["INCOME_BELOW_MINIMUM"]


def _amount_with_odd_half_emi() -> tuple[int, int]:
    """A personal loan whose EMI doubled is not a whole rupee, so income can sit 1 rupee either side of 2x EMI."""
    rate = oracles.PRODUCT_RATES["PERSONAL"]
    for amount in range(400_000, 401_000):
        emi = oracles.emi_paise(amount * 100, rate, 12)
        if (2 * emi) % 100:
            return amount, emi
    raise AssertionError("no suitable amount found")


@pytest.mark.parametrize("eligible", [False, True], ids=["emi-just-over-half", "emi-just-under-half"])
def test_emi_may_not_exceed_half_of_income(customer_api, eligible):
    amount, emi_paise = _amount_with_odd_half_emi()
    income = (2 * emi_paise) // 100 + (1 if eligible else 0)  # whole rupees just below / above 2 x EMI

    _, response = _submit_draft(customer_api, amount=amount, tenure_months=12, monthly_income=income)

    if eligible:
        expect_status(response, 202)
    else:
        assert expect_status(response, 422).json()["error"]["reasons"] == ["EMI_ABOVE_HALF_OF_INCOME"]


def test_every_failed_rule_is_reported_at_once(make_customer, server_today):
    young = make_customer(date_of_birth=factories.birth_date_for_age(19, server_today).isoformat())

    body = expect_status(_submit_draft(young.api, monthly_income=1_000)[1], 422).json()

    assert body["error"]["code"] == "NOT_ELIGIBLE"
    assert sorted(body["error"]["reasons"]) == ["AGE_OUT_OF_RANGE", "EMI_ABOVE_HALF_OF_INCOME", "INCOME_BELOW_MINIMUM"]


def test_refused_application_stays_a_draft(customer_api):
    draft, response = _submit_draft(customer_api, monthly_income=1_000)

    expect_status(response, 422)
    assert expect_status(customer_api.get_loan(draft["id"]), 200).json()["status"] == "DRAFT"
