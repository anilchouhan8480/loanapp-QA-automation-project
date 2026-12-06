"""Step definitions shared by every feature file. Steps drive the public API, like the other API tests."""

from __future__ import annotations

import re

import pytest
from pytest_bdd import given, parsers, then, when

from framework import workflows
from framework.api.client import expect_status
from framework.data import factories

STORY_TAG = re.compile(r"US-\d{2}")


def pytest_bdd_apply_tag(tag: str, function) -> bool | None:
    """Gherkin tags like @US-06 become @pytest.mark.story("US-06") for the traceability report."""
    if STORY_TAG.fullmatch(tag):
        pytest.mark.story(tag)(function)
        return True
    return None


@pytest.fixture
def context() -> dict:
    """Scratchpad that carries values from one step to the next."""
    return {}


@given(parsers.parse("a customer aged {age:d}"), target_fixture="applicant")
def customer_of_age(make_customer, server_today, age):
    return make_customer(date_of_birth=factories.birth_date_for_age(age, server_today).isoformat())


@given(parsers.parse("a customer aged {age:d} whose next birthday is {when}"), target_fixture="applicant")
def customer_with_birthday(make_customer, server_today, age, when):
    if when == "tomorrow":
        birth = factories.birth_date_for_age(age, server_today, birthday_in_days=1)
    else:  # the birthday was today, so the next one is a year away
        birth = factories.birth_date_for_age(age, server_today)
    return make_customer(date_of_birth=birth.isoformat())


@given(parsers.parse("a personal loan draft of {amount:d} rupees over {months:d} months"))
def loan_terms(context, amount, months):
    context["terms"] = {"product": "PERSONAL", "amount": amount, "tenure_months": months}


@given(parsers.parse("the customer is {employment} with a monthly income of {income:d} rupees"))
def income(applicant, context, employment, income):
    draft = workflows.create_draft(applicant.api, **context["terms"], employment_type=employment, monthly_income=income)
    workflows.upload_pan_card(applicant.api, draft["id"])
    context["loan"] = draft


@given("the customer has submitted the application with a PAN card")
def submitted(applicant, context):
    expect_status(applicant.api.submit(context["loan"]["id"]), 202)


@given("the credit check has passed")
def credit_check_passed(applicant, context, credit_check_timeout):
    status = workflows.wait_for_status(
        applicant.api, context["loan"]["id"], "UNDER_REVIEW", "REJECTED", timeout=credit_check_timeout
    )
    assert status == "UNDER_REVIEW"


@given("the loan officer has recommended the application")
def recommended(officer_api, context):
    expect_status(officer_api.act(context["loan"]["id"], "recommend", "Verified."), 200)


@when("the customer submits the application")
def submit(applicant, context):
    context["response"] = applicant.api.submit(context["loan"]["id"])


@when("the loan officer recommends the application")
def officer_recommends(officer_api, context):
    context["response"] = expect_status(officer_api.act(context["loan"]["id"], "recommend", "Verified."), 200)


@when("the branch manager approves the application")
def manager_approves(manager_api, context):
    context["response"] = expect_status(manager_api.act(context["loan"]["id"], "approve", "Approved."), 200)


@when("the loan officer tries to approve the application")
def officer_tries_to_approve(officer_api, context):
    context["response"] = officer_api.act(context["loan"]["id"], "approve")


@when("the branch manager tries to approve the application")
def manager_tries_to_approve(manager_api, context):
    context["response"] = manager_api.act(context["loan"]["id"], "approve")


@when(parsers.parse('the loan officer rejects the application saying "{remarks}"'))
def officer_rejects(officer_api, context, remarks):
    context["response"] = expect_status(officer_api.act(context["loan"]["id"], "reject", remarks), 200)


@then("the application is accepted")
def accepted(context):
    expect_status(context["response"], 202)


@then(parsers.parse("the application is refused because {reason}"))
def refused(context, reason):
    body = expect_status(context["response"], 422).json()
    assert body["error"]["reasons"] == [reason]


@then(parsers.parse("the request is refused with HTTP {status:d}"))
def refused_with(context, status):
    expect_status(context["response"], status)


@then(parsers.parse("the application status is {status}"))
def status_is(applicant, context, status):
    assert applicant.api.get_loan(context["loan"]["id"]).json()["status"] == status


@then(parsers.parse("the customer has a repayment schedule of {count:d} monthly installments"))
def schedule_has(applicant, context, count):
    rows = expect_status(applicant.api.schedule(context["loan"]["id"]), 200).json()["installments"]
    assert len(rows) == count
    assert rows[-1]["balance"] == 0


@then(parsers.parse('the audit trail ends with REJECTED by the loan officer saying "{remarks}"'))
def audit_ends_with_rejection(applicant, context, remarks):
    last = applicant.api.history(context["loan"]["id"]).json()[-1]
    assert (last["action"], last["actor_role"], last["remarks"]) == ("REJECTED", "OFFICER", remarks)
