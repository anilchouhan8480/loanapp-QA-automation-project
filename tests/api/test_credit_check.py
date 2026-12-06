"""Background credit check (US-07)."""

from __future__ import annotations

import time

import allure
import pytest

from framework import workflows
from framework.api.client import expect_status
from framework.data import factories

pytestmark = [allure.feature("Credit check"), pytest.mark.story("US-07")]


@pytest.mark.parametrize(
    ("score", "status", "band"),
    [
        pytest.param(300, "REJECTED", "POOR", id="300-lowest"),
        pytest.param(649, "REJECTED", "POOR", id="649-just-below-cutoff"),
        pytest.param(650, "UNDER_REVIEW", "FAIR", id="650-cutoff"),
        pytest.param(699, "UNDER_REVIEW", "FAIR", id="699"),
        pytest.param(700, "UNDER_REVIEW", "GOOD", id="700"),
        pytest.param(749, "UNDER_REVIEW", "GOOD", id="749"),
        pytest.param(750, "UNDER_REVIEW", "EXCELLENT", id="750"),
        pytest.param(900, "UNDER_REVIEW", "EXCELLENT", id="900-highest"),
    ],
)
def test_credit_score_decides_the_route(customer_api, credit_check_timeout, score, status, band):
    loan = workflows.after_credit_check(customer_api, timeout=credit_check_timeout, pan=factories.pan_with_score(score))

    assert (loan["status"], loan["credit_score"], loan["credit_band"]) == (status, score, band)
    assert loan["decision_reasons"] == (["LOW_CREDIT_SCORE"] if status == "REJECTED" else [])


@pytest.mark.smoke
def test_submit_answers_immediately_and_checks_in_the_background(customer_api, credit_check_timeout):
    loan = workflows.submitted(customer_api)

    assert loan["status"] == "SUBMITTED"
    assert loan["credit_score"] is None
    status = workflows.wait_for_status(customer_api, loan["id"], "UNDER_REVIEW", timeout=credit_check_timeout)
    assert status == "UNDER_REVIEW"


@pytest.mark.story("US-11")
def test_application_cancelled_during_the_check_stays_cancelled(customer_api, credit_check_timeout):
    loan = workflows.submitted(customer_api)
    expect_status(customer_api.act(loan["id"], "cancel"), 200)

    time.sleep(3)  # longer than the credit check delay (1.5 s): give the background job its chance to misbehave

    after = expect_status(customer_api.get_loan(loan["id"]), 200).json()
    actions = [event["action"] for event in customer_api.history(loan["id"]).json()]
    assert after["status"] == "CANCELLED"
    assert "CREDIT_CHECKED" not in actions
