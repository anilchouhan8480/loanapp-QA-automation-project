"""Draft applications (US-04) and their visibility (US-15)."""

from __future__ import annotations

import re

import allure
import pytest

from framework import oracles, workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.data import factories
from framework.money import paise_to_rupees, to_decimal

pytestmark = allure.feature("Loan applications")


@pytest.mark.smoke
@pytest.mark.story("US-04")
def test_customer_can_save_a_draft(customer_api, customer):
    request = factories.loan_request(product="VEHICLE", amount=800_000, tenure_months=60)
    request["pan"] = request["pan"].lower()

    loan = expect_status(customer_api.create_loan(request), 201).json()

    assert_schema(loan, "loan")
    assert loan["status"] == "DRAFT"
    assert re.fullmatch(r"LP-\d{4}-\d{6}", loan["reference"])
    assert loan["customer_id"] == customer.id
    assert loan["pan"] == request["pan"].upper()
    vehicle_emi = oracles.emi_paise(80_000_000, oracles.PRODUCT_RATES["VEHICLE"], 60)
    assert to_decimal(loan["emi"]) == paise_to_rupees(vehicle_emi)
    assert loan["allowed_actions"] == ["submit", "cancel"]


@pytest.mark.story("US-04")
@pytest.mark.parametrize(
    "pan",
    [
        pytest.param("ABCPE1234", id="9-characters"),
        pytest.param("ABCPE12345", id="ends-with-digit"),
        pytest.param("1BCPE1234F", id="starts-with-digit"),
        pytest.param("ABCPE-234F", id="punctuation"),
        pytest.param("ABCCE1234F", id="company-pan-4th-char-C"),
        pytest.param("ABCFE1234F", id="firm-pan-4th-char-F"),
        pytest.param("ABCHE1234F", id="family-pan-4th-char-H"),
    ],
)
def test_only_valid_individual_pans_are_accepted(customer_api, pan):
    body = expect_status(customer_api.create_loan(factories.loan_request(pan=pan)), 422).json()

    assert_schema(body, "error")
    assert "pan" in {error["field"] for error in body["error"]["fields"]}


@pytest.mark.story("US-04")
def test_draft_can_be_changed_and_emi_is_recalculated(customer_api):
    loan = workflows.create_draft(customer_api)

    changed = expect_status(
        customer_api.update_loan(
            loan["id"], factories.loan_request(product="EDUCATION", amount=600_000, tenure_months=84)
        ),
        200,
    ).json()

    assert changed["product"] == "EDUCATION"
    assert changed["tenure_months"] == 84
    expected = oracles.emi_paise(60_000_000, oracles.PRODUCT_RATES["EDUCATION"], 84)
    assert to_decimal(changed["emi"]) == paise_to_rupees(expected)


@pytest.mark.story("US-04")
def test_submitted_application_can_no_longer_be_changed(customer_api):
    loan = workflows.submitted(customer_api)

    response = expect_status(customer_api.update_loan(loan["id"], factories.loan_request()), 409)

    assert response.json()["error"]["code"] == "NOT_EDITABLE"


@pytest.mark.story("US-04")
def test_staff_cannot_apply_for_loans(officer_api):
    expect_status(officer_api.create_loan(factories.loan_request()), 403)


@pytest.mark.story("US-04", "US-15")
def test_customers_list_only_their_own_loans_newest_first(make_customer):
    alice, bob = make_customer(), make_customer()
    first = workflows.create_draft(alice.api)
    second = workflows.create_draft(alice.api, product="EDUCATION", amount=100_000, tenure_months=24)
    workflows.create_draft(bob.api)

    page = expect_status(alice.api.list_loans(), 200).json()

    assert_schema(page, "loan_page")
    assert [loan["id"] for loan in page["items"]] == [second["id"], first["id"]]
    assert page["total"] == 2


@pytest.mark.story("US-04")
def test_loan_list_pages_and_filters(customer_api):
    for _ in range(3):
        workflows.create_draft(customer_api)
    workflows.create_draft(customer_api, product="EDUCATION", amount=100_000, tenure_months=24)

    first_page = expect_status(customer_api.list_loans(page=1, page_size=2), 200).json()
    third_page = expect_status(customer_api.list_loans(page=3, page_size=2), 200).json()
    education = expect_status(customer_api.list_loans(product="EDUCATION"), 200).json()

    assert (len(first_page["items"]), first_page["total"]) == (2, 4)
    assert third_page["items"] == []
    assert [loan["product"] for loan in education["items"]] == ["EDUCATION"]


@pytest.mark.story("US-15")
def test_staff_cannot_see_a_customers_draft(customer_api, officer_api):
    loan = workflows.create_draft(customer_api)

    expect_status(officer_api.get_loan(loan["id"]), 404)
    assert loan["id"] not in {item["id"] for item in officer_api.list_loans(page_size=100).json()["items"]}
