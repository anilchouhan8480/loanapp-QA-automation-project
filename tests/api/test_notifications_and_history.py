"""Notifications (US-12) and the audit trail as seen through the API (US-13)."""

from __future__ import annotations

import allure
import pytest

from framework import workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.data.factories import pan_with_score

pytestmark = allure.feature("Notifications and audit trail")


@pytest.mark.story("US-12")
def test_customer_is_notified_at_each_decision(customer_api, officer_api, manager_api, credit_check_timeout):
    loan = workflows.approved(customer_api, officer_api, manager_api, timeout=credit_check_timeout)

    inbox = expect_status(customer_api.notifications(), 200).json()

    assert_schema(inbox, "notifications")
    messages = [item["message"] for item in inbox["items"] if item["loan_id"] == loan["id"]]
    assert len(messages) == 3
    assert all(loan["reference"] in message for message in messages)
    assert "approved" in messages[0]
    assert "recommended" in messages[1]
    assert "credit check" in messages[2]
    assert inbox["unread"] == 3


@pytest.mark.story("US-12")
def test_low_score_rejection_is_explained(customer_api, credit_check_timeout):
    loan = workflows.after_credit_check(customer_api, timeout=credit_check_timeout, pan=pan_with_score(600))

    message = customer_api.notifications().json()["items"][0]["message"]
    assert loan["reference"] in message
    assert "credit score" in message


@pytest.mark.story("US-12")
def test_notifications_can_be_marked_read(customer_api, credit_check_timeout):
    workflows.under_review(customer_api, timeout=credit_check_timeout)

    after = expect_status(customer_api.mark_notifications_read(), 200).json()

    assert after["unread"] == 0
    assert all(item["is_read"] for item in after["items"])


@pytest.mark.story("US-12", "US-15")
def test_notifications_are_private(make_customer, credit_check_timeout):
    alice, bob = make_customer(), make_customer()
    workflows.under_review(alice.api, timeout=credit_check_timeout)

    assert bob.api.notifications().json() == {"unread": 0, "items": []}


@pytest.mark.story("US-13")
def test_audit_trail_records_every_step_in_order(customer_api, officer_api, manager_api, credit_check_timeout):
    loan = workflows.approved(customer_api, officer_api, manager_api, timeout=credit_check_timeout)

    history = expect_status(customer_api.history(loan["id"]), 200).json()

    assert_schema(history, "history")
    assert [(e["action"], e["actor_role"]) for e in history] == [
        ("CREATED", "CUSTOMER"),
        ("DOCUMENT_UPLOADED", "CUSTOMER"),
        ("SUBMITTED", "CUSTOMER"),
        ("CREDIT_CHECKED", "SYSTEM"),
        ("RECOMMENDED", "OFFICER"),
        ("APPROVED", "MANAGER"),
    ]
    changes = [(e["from_status"], e["to_status"]) for e in history if e["from_status"] != e["to_status"]]
    assert changes == [
        (None, "DRAFT"),
        ("DRAFT", "SUBMITTED"),
        ("SUBMITTED", "UNDER_REVIEW"),
        ("UNDER_REVIEW", "PENDING_APPROVAL"),
        ("PENDING_APPROVAL", "APPROVED"),
    ]


@pytest.mark.story("US-13")
def test_rejection_is_audited_with_actor_and_reason(customer_api, manager_api, officer_api, credit_check_timeout):
    loan = workflows.pending_approval(customer_api, officer_api, timeout=credit_check_timeout)
    expect_status(manager_api.act(loan["id"], "reject", "Debt-to-income ratio too high."), 200)

    last = customer_api.history(loan["id"]).json()[-1]

    assert (last["action"], last["actor_name"], last["actor_role"]) == ("REJECTED", "Arjun Mehta", "MANAGER")
    assert (last["from_status"], last["to_status"]) == ("PENDING_APPROVAL", "REJECTED")
    assert last["remarks"] == "Debt-to-income ratio too high."
