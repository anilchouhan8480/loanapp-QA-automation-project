"""Access control: authentication on every protected endpoint, role checks and IDOR (US-15)."""

from __future__ import annotations

import allure
import pytest

from framework import workflows
from framework.api.client import HttpClient, expect_status
from framework.contracts import assert_schema

pytestmark = allure.feature("Access control")

PROTECTED = [
    ("GET", "/api/me"),
    ("GET", "/api/loans"),
    ("POST", "/api/loans"),
    ("GET", "/api/loans/1"),
    ("PUT", "/api/loans/1"),
    ("GET", "/api/loans/1/status"),
    ("POST", "/api/loans/1/documents"),
    ("GET", "/api/loans/1/documents/1"),
    ("POST", "/api/loans/1/submit"),
    ("POST", "/api/loans/1/cancel"),
    ("POST", "/api/loans/1/recommend"),
    ("POST", "/api/loans/1/reject"),
    ("POST", "/api/loans/1/approve"),
    ("GET", "/api/loans/1/schedule"),
    ("GET", "/api/loans/1/history"),
    ("GET", "/api/notifications"),
    ("POST", "/api/notifications/read"),
    ("GET", "/api/dashboard"),
    ("GET", "/api/reports/loans.csv"),
]


@pytest.mark.story("US-02", "US-15")
@pytest.mark.parametrize(("method", "path"), PROTECTED, ids=[f"{m} {p}" for m, p in PROTECTED])
def test_protected_endpoints_require_sign_in(settings, method, path):
    response = HttpClient(settings.base_url).request(method, path)

    expect_status(response, 401)
    assert_schema(response.json(), "error")
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.story("US-14", "US-15")
@pytest.mark.parametrize("path", ["/api/dashboard", "/api/reports/loans.csv"])
@pytest.mark.parametrize("role", ["customer_api", "officer_api"])
def test_only_managers_see_reports(request, role, path):
    client = request.getfixturevalue(role)

    expect_status(client.get(path), 403)


@pytest.fixture
def other_customers_approved_loan(make_customer, officer_api, manager_api, credit_check_timeout) -> dict:
    owner = make_customer()
    loan = workflows.approved(owner.api, officer_api, manager_api, timeout=credit_check_timeout)
    return {"loan": loan, "document_id": loan["documents"][0]["id"]}


@pytest.mark.story("US-15")
@pytest.mark.parametrize(
    "path",
    [
        "/api/loans/{id}",
        "/api/loans/{id}/status",
        "/api/loans/{id}/schedule",
        "/api/loans/{id}/history",
        "/api/loans/{id}/documents/{document_id}",
    ],
    ids=["loan", "status", "schedule", "history", "document-download"],
)
def test_customer_cannot_read_another_customers_loan(customer_api, other_customers_approved_loan, path):
    target = path.format(
        id=other_customers_approved_loan["loan"]["id"], document_id=other_customers_approved_loan["document_id"]
    )

    response = expect_status(customer_api.get(target), 404)

    # 404, not 403: the response must not even confirm that the loan exists.
    assert response.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.story("US-15")
@pytest.mark.parametrize("action", ["cancel", "approve"])
def test_customer_cannot_act_on_another_customers_loan(make_customer, customer_api, credit_check_timeout, action):
    owner = make_customer()
    loan = workflows.under_review(owner.api, timeout=credit_check_timeout)

    expect_status(customer_api.act(loan["id"], action), 404)
    assert owner.api.get_loan(loan["id"]).json()["status"] == "UNDER_REVIEW"


@pytest.mark.story("US-15")
def test_loan_ids_are_not_enumerable(customer_api):
    own = workflows.create_draft(customer_api)

    neighbours = [customer_api.get_loan(loan_id).status_code for loan_id in range(max(1, own["id"] - 5), own["id"])]

    assert set(neighbours) <= {404}
