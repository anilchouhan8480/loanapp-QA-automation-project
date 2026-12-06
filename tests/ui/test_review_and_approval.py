"""Maker-checker through the browser: three users in three browser contexts (US-08, US-09, US-10)."""

from __future__ import annotations

import allure
import pytest
from playwright.sync_api import expect

from framework import oracles, workflows
from framework.money import format_inr, paise_to_rupees
from framework.pages import LoanPage, QueuePage

pytestmark = allure.feature("Review and approval (UI)")


@pytest.mark.smoke
@pytest.mark.story("US-08", "US-09", "US-10", "US-13")
def test_officer_recommends_manager_approves_customer_sees_schedule(sessions, customer, settings, credit_check_timeout):
    loan = workflows.under_review(customer.api, timeout=credit_check_timeout, amount=300_000, tenure_months=36)
    reference = loan["reference"]

    with allure.step("Loan officer recommends the application"):
        officer = sessions.page_for(settings.officer_email, settings.officer_password)
        queue = QueuePage(officer).open()
        queue.search(reference)
        queue.open_loan(reference)
        LoanPage(officer).recommend("Salary slips verified.")
        expect(queue.flash).to_have_text(f"{reference} was recommended for approval.")

    with allure.step("Branch manager approves it"):
        manager = sessions.page_for(settings.manager_email, settings.manager_password)
        manager_queue = QueuePage(manager).open()
        manager_queue.search(reference)
        manager_queue.open_loan(reference)
        LoanPage(manager).approve("Approved as recommended.")
        expect(manager_queue.flash).to_have_text(f"{reference} was approved and its repayment schedule was created.")

    with allure.step("Customer sees the approval and the repayment schedule"):
        page = LoanPage(sessions.page_for(customer.email, customer.password)).open_loan(loan["id"])
        page.expect_status("APPROVED")
        expected = oracles.schedule(30_000_000, oracles.PRODUCT_RATES["PERSONAL"], 36)
        first = expected[0]
        expect(page.schedule_rows).to_have_count(12)
        expect(page.schedule_summary).to_contain_text("Showing installments 1 to 12 of 36")
        expect(page.schedule_rows.first.locator("td")).to_have_text(
            [
                "1",
                _any_date(),
                *(
                    format_inr(paise_to_rupees(v))
                    for v in (first.payment, first.principal, first.interest, first.balance)
                ),
            ]
        )
        page.schedule_page(3)
        expect(page.schedule_rows.last.locator("td").last).to_have_text("₹0.00")
        expect(page.timeline_events.filter(has_text="Recommended for approval")).to_contain_text("Priya Sharma")
        expect(page.timeline_events.filter(has_text="Approved")).to_contain_text("Arjun Mehta")


def _any_date():
    import re

    return re.compile(r"\d{2} \w{3} \d{4}")


@pytest.mark.story("US-08")
def test_queue_shows_the_oldest_application_first(officer_page, make_customer, credit_check_timeout):
    older = workflows.under_review(make_customer().api, timeout=credit_check_timeout)
    newer = workflows.under_review(make_customer().api, timeout=credit_check_timeout)

    references = QueuePage(officer_page).open().references()

    assert references.index(older["reference"]) < references.index(newer["reference"])


@pytest.mark.story("US-08")
def test_queue_search_by_reference(officer_page, customer, credit_check_timeout):
    loan = workflows.under_review(customer.api, timeout=credit_check_timeout)
    queue = QueuePage(officer_page).open()

    queue.search(loan["reference"])
    expect(queue.rows).to_have_count(1)

    queue.search("LP-1999-000000")
    expect(queue.empty_message).to_have_text('No applications match "LP-1999-000000".')


@pytest.mark.story("US-09")
def test_loan_officer_gets_no_approve_button(officer_page, customer, officer_api, credit_check_timeout):
    loan = workflows.pending_approval(customer.api, officer_api, timeout=credit_check_timeout)

    page = LoanPage(officer_page).open_loan(loan["id"])

    page.expect_status("PENDING_APPROVAL")
    expect(page.page.get_by_role("button", name="Approve")).to_have_count(0)
    expect(page.page.get_by_role("button", name="Recommend for approval")).to_have_count(0)


@pytest.mark.story("US-08")
def test_rejecting_without_a_reason_is_explained(officer_page, customer, credit_check_timeout):
    loan = workflows.under_review(customer.api, timeout=credit_check_timeout)
    page = LoanPage(officer_page).open_loan(loan["id"])

    page.reject("no")

    expect(page.flash).to_have_text("Give a reason for the rejection: Enter at least 5 characters.")
    page.expect_status("UNDER_REVIEW")


@pytest.mark.story("US-14", "US-15")
def test_customer_cannot_open_the_dashboard(customer_page):
    customer_page.goto("/dashboard")

    expect(customer_page.get_by_test_id("error-page")).to_have_attribute("data-status-code", "403")


@pytest.mark.story("US-15")
def test_customer_cannot_open_someone_elses_loan(customer_page, make_customer):
    loan = workflows.create_draft(make_customer().api)

    customer_page.goto(f"/loans/{loan['id']}")

    expect(customer_page.get_by_test_id("error-page")).to_have_attribute("data-status-code", "404")
