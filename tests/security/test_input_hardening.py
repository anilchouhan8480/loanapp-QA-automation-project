"""Hostile input: injection strings, control characters, mass assignment, out-of-range values."""

from __future__ import annotations

import allure
import pytest
import requests

from framework import workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.data import factories

pytestmark = allure.feature("Input hardening")

INJECTION_STRINGS = [
    "' OR '1'='1",
    "admin'--",
    '"; DROP TABLE users; --',
    "<script>alert(1)</script>@example.com",
    "${7*7}{{7*7}}",
    "../../etc/passwd",
]


@pytest.mark.story("US-02")
@pytest.mark.parametrize("payload", INJECTION_STRINGS)
def test_login_treats_injection_strings_as_plain_text(anon_api, payload):
    response = anon_api.login(payload, payload)

    assert response.status_code == 401, "a 500 here would mean the input reached a query or template unescaped"
    assert_schema(response.json(), "error")


@pytest.mark.story("US-08")
@pytest.mark.parametrize("payload", INJECTION_STRINGS)
def test_queue_search_treats_injection_strings_as_plain_text(settings, officer_api, payload):
    session = requests.Session()
    session.post(
        f"{settings.base_url}/login",
        timeout=10,
        data={"email": settings.officer_email, "password": settings.officer_password},
    )

    response = session.get(f"{settings.base_url}/queue", params={"q": payload[:30]}, timeout=10)

    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in response.text


@pytest.mark.story("US-04")
@pytest.mark.parametrize(
    "extra",
    [{"status": "APPROVED"}, {"customer_id": 1}, {"credit_score": 900}, {"annual_rate": 0.1}],
    ids=["status", "customer_id", "credit_score", "annual_rate"],
)
def test_mass_assignment_is_rejected(customer_api, extra):
    body = expect_status(customer_api.create_loan({**factories.loan_request(), **extra}), 422).json()

    assert list(extra) == [error["field"] for error in body["error"]["fields"]]


@pytest.mark.story("US-04")
@pytest.mark.parametrize(
    "build_pan",
    [lambda: "ABC\x00E1234F", lambda: "ABCP\x1bE234F", lambda: chr(0xD800) + "ABCPE123"],
    ids=["null-byte", "escape-character", "lone-surrogate"],  # built lazily: reports can't store a lone surrogate
)
def test_control_characters_are_rejected(customer_api, build_pan):
    body = expect_status(customer_api.create_loan(factories.loan_request(pan=build_pan())), 422).json()

    assert body["error"]["fields"][0]["field"] == "pan"


@pytest.mark.story("US-04")
@pytest.mark.parametrize(
    "change",
    [
        {"amount": 10**30},
        {"amount": -1},
        {"tenure_months": 10**6},
        {"monthly_income": -5},
        {"amount": True},
        {"amount": "1e5"},
        {"product": None},
    ],
    ids=[
        "huge-amount",
        "negative-amount",
        "huge-tenure",
        "negative-income",
        "boolean-amount",
        "exponent-string",
        "null-product",
    ],
)
def test_out_of_range_values_are_rejected(customer_api, change):
    expect_status(customer_api.create_loan({**factories.loan_request(), **change}), 422)


@pytest.mark.parametrize("loan_id", ["0", "-1", "2147483648", "1.5", "abc", "1 OR 1=1"])
def test_bad_path_ids_are_validation_errors(customer_api, loan_id):
    response = customer_api.get(f"/api/loans/{loan_id}")

    expect_status(response, 422)
    assert_schema(response.json(), "error")


def test_malformed_json_is_a_clean_validation_error(customer_api):
    response = customer_api.post("/api/loans", data="{not json", headers={"Content-Type": "application/json"})

    body = expect_status(response, 422).json()
    assert body["error"]["fields"][0]["field"] == "body"


@pytest.mark.story("US-13")
def test_remarks_are_stored_verbatim_not_interpreted(customer_api, officer_api, credit_check_timeout):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)
    remarks = "<b>bold</b> & 'quotes' \"double\" -- ; DROP"

    expect_status(officer_api.act(loan["id"], "reject", remarks), 200)

    assert customer_api.get_loan(loan["id"]).json()["decision_remarks"] == remarks


@pytest.mark.story("US-13", "US-15")
def test_remarks_are_html_escaped_in_the_page_source(settings, customer, officer_api, credit_check_timeout):
    """Server-side check of the stored-XSS defence, without a browser (the UI test checks the DOM)."""
    loan = workflows.under_review(customer.api, timeout=credit_check_timeout)
    payload = '<img src=x data-testid="xss-probe">'
    expect_status(officer_api.act(loan["id"], "reject", payload), 200)
    session = requests.Session()
    session.post(
        f"{settings.base_url}/login", data={"email": customer.email, "password": customer.password}, timeout=10
    )

    html = session.get(f"{settings.base_url}/loans/{loan['id']}", timeout=10).text

    assert payload not in html
    assert "&lt;img src=x data-testid=&#34;xss-probe&#34;&gt;" in html
