"""Maker-checker workflow (US-08, US-09, US-11).

The permission matrix is generated from a small model of the rules (`expected_status`), so all
3 actors x 4 actions x 6 statuses = 72 combinations are checked, not just the happy path.
"""

from __future__ import annotations

import allure
import pytest

from framework import workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema

pytestmark = allure.feature("Review and approval workflow")

STATUSES = ["DRAFT", "UNDER_REVIEW", "PENDING_APPROVAL", "APPROVED", "REJECTED", "CANCELLED"]
ACTIONS = {"cancel": "CANCELLED", "recommend": "PENDING_APPROVAL", "reject": "REJECTED", "approve": "APPROVED"}
STORIES = {"cancel": ("US-11",), "recommend": ("US-08",), "reject": ("US-08", "US-09"), "approve": ("US-09",)}
ALLOWED = {
    ("customer", "cancel"): {"DRAFT", "UNDER_REVIEW"},
    ("officer", "recommend"): {"UNDER_REVIEW"},
    ("officer", "reject"): {"UNDER_REVIEW"},
    ("manager", "approve"): {"PENDING_APPROVAL"},
    ("manager", "reject"): {"PENDING_APPROVAL"},
}


def expected_status(actor: str, action: str, status: str) -> int:
    """The access model: staff can't see drafts (404); a role never allowed an action gets 403;
    an allowed role in the wrong status gets 409."""
    if actor != "customer" and status == "DRAFT":
        return 404
    if (actor, action) not in ALLOWED:
        return 403
    return 200 if status in ALLOWED[(actor, action)] else 409


def arrange(status: str, customer, officer, manager, timeout: float) -> dict:
    if status == "DRAFT":
        return workflows.create_draft(customer)
    if status == "CANCELLED":
        loan = workflows.create_draft(customer)
        return expect_status(customer.act(loan["id"], "cancel"), 200).json()
    if status == "REJECTED":
        loan = workflows.under_review(customer, timeout=timeout)
        return expect_status(officer.act(loan["id"], "reject", "Income could not be verified."), 200).json()
    if status == "UNDER_REVIEW":
        return workflows.under_review(customer, timeout=timeout)
    if status == "PENDING_APPROVAL":
        return workflows.pending_approval(customer, officer, timeout=timeout)
    return workflows.approved(customer, officer, manager, timeout=timeout)


MATRIX = [
    pytest.param(
        actor,
        action,
        status,
        expected_status(actor, action, status),
        id=f"{actor}-{action}-{status}-{expected_status(actor, action, status)}",
        marks=pytest.mark.story(*STORIES[action]),
    )
    for actor in ("customer", "officer", "manager")
    for action in ACTIONS
    for status in STATUSES
]


@pytest.mark.parametrize(("actor", "action", "status", "http_status"), MATRIX)
def test_permission_matrix(
    customer_api, officer_api, manager_api, credit_check_timeout, actor, action, status, http_status
):
    loan = arrange(status, customer_api, officer_api, manager_api, credit_check_timeout)
    client = {"customer": customer_api, "officer": officer_api, "manager": manager_api}[actor]

    response = expect_status(client.act(loan["id"], action, "Checked by the permission matrix."), http_status)

    after = expect_status(customer_api.get_loan(loan["id"]), 200).json()["status"]
    if http_status == 200:
        assert after == ACTIONS[action]
    else:
        assert_schema(response.json(), "error")
        assert after == status, "a refused action must not change the application"


@pytest.mark.smoke
@pytest.mark.story("US-08", "US-09")
def test_officer_recommends_and_manager_approves(customer_api, officer_api, manager_api, credit_check_timeout):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)

    recommended = expect_status(officer_api.act(loan["id"], "recommend", "Salary slips verified."), 200).json()
    approved = expect_status(manager_api.act(loan["id"], "approve", "Approved."), 200).json()

    assert_schema(approved, "loan")
    assert recommended["status"] == "PENDING_APPROVAL"
    assert recommended["recommended_by"] == "Priya Sharma"
    assert approved["status"] == "APPROVED"
    assert approved["decided_by"] == "Arjun Mehta"
    assert approved["decided_at"] is not None
    assert approved["decision_remarks"] == "Approved."


@pytest.mark.story("US-09")
def test_loan_officer_cannot_give_final_approval(customer_api, officer_api, credit_check_timeout):
    loan = workflows.pending_approval(customer_api, officer_api, timeout=credit_check_timeout)

    expect_status(officer_api.act(loan["id"], "approve"), 403)


@pytest.mark.story("US-09")
def test_manager_cannot_skip_the_officer_review(customer_api, manager_api, credit_check_timeout):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)

    response = expect_status(manager_api.act(loan["id"], "approve"), 409)

    assert response.json()["error"]["code"] == "INVALID_TRANSITION"


@pytest.mark.story("US-08")
@pytest.mark.parametrize(
    ("remarks", "status"),
    [(None, 422), ("   ", 422), ("abcd", 422), ("abcde", 200)],
    ids=["no-remarks", "only-spaces", "4-characters", "5-characters"],
)
def test_rejection_needs_a_reason_of_at_least_5_characters(
    customer_api, officer_api, credit_check_timeout, remarks, status
):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)

    response = expect_status(officer_api.act(loan["id"], "reject", remarks), status)

    if status == 422:
        assert "remarks" in {error["field"] for error in response.json()["error"]["fields"]}
    else:
        body = response.json()
        assert body["decision_reasons"] == ["MANUAL_REVIEW"]
        assert (body["decided_by"], body["decision_remarks"]) == ("Priya Sharma", "abcde")


@pytest.mark.story("US-08")
def test_actions_offered_match_the_role_and_status(customer_api, officer_api, manager_api, credit_check_timeout):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)

    assert customer_api.get_loan(loan["id"]).json()["allowed_actions"] == ["cancel"]
    assert officer_api.get_loan(loan["id"]).json()["allowed_actions"] == ["recommend", "reject"]
    assert manager_api.get_loan(loan["id"]).json()["allowed_actions"] == []
