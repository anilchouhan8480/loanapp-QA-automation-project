"""Stored XSS: review remarks written by staff are shown to customers as text, never as HTML."""

from __future__ import annotations

import allure
import pytest
from playwright.sync_api import expect

from framework import workflows
from framework.api.client import expect_status
from framework.pages import LoanPage

pytestmark = [pytest.mark.ui, allure.feature("Stored XSS"), pytest.mark.story("US-13", "US-15")]

PAYLOAD = '<img src="x" data-testid="xss-probe" alt="probe"><b>bold</b>'


def test_review_remarks_are_rendered_as_text(customer, customer_page, officer_api, credit_check_timeout):
    loan = workflows.under_review(customer.api, timeout=credit_check_timeout)
    expect_status(officer_api.act(loan["id"], "reject", PAYLOAD), 200)

    page = LoanPage(customer_page).open_loan(loan["id"])

    expect(page.decision_remarks).to_have_text(PAYLOAD)
    expect(page.timeline_events.last).to_contain_text(PAYLOAD)
    # The Content-Security-Policy would block script execution anyway, so check the DOM itself:
    expect(customer_page.get_by_test_id("xss-probe")).to_have_count(0)
