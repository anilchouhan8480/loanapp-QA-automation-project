"""The customer's journey through the browser: apply, upload, submit, watch the status, cancel."""

from __future__ import annotations

import allure
import pytest
from playwright.sync_api import expect

from framework import oracles, workflows
from framework.data import factories, files
from framework.money import format_inr, paise_to_rupees
from framework.pages import ApplyPage, LoanPage, LoansPage

pytestmark = allure.feature("Customer journey (UI)")


@pytest.mark.smoke
@pytest.mark.story("US-04", "US-05", "US-06", "US-07")
def test_customer_applies_uploads_and_submits(customer_page, credit_check_timeout):
    request = factories.loan_request(amount=250_000, tenure_months=24)
    expected_emi = format_inr(paise_to_rupees(oracles.emi_paise(25_000_000, oracles.PRODUCT_RATES["PERSONAL"], 24)))
    apply = ApplyPage(customer_page).open()

    apply.fill(request)
    expect(apply.emi_preview).to_have_text(f"{expected_emi} per month")
    apply.save_draft()

    loan = LoanPage(customer_page)
    loan.expect_status("DRAFT")
    expect(loan.page.get_by_test_id("emi")).to_have_text(expected_emi)
    loan.upload("PAN card", "pan-card.pdf", files.pdf(), "application/pdf")
    expect(loan.documents).to_have_count(1)
    loan.submit_application()
    loan.expect_status("UNDER_REVIEW", timeout=credit_check_timeout * 1000)


@pytest.mark.story("US-07", "US-12")
def test_status_updates_on_screen_without_a_reload(customer_page, customer, credit_check_timeout):
    loan = workflows.submitted(customer.api)
    page = LoanPage(customer_page).open_loan(loan["id"])
    page.expect_status("SUBMITTED")

    # No page.reload() here: the page itself polls and refreshes when the background check finishes.
    page.expect_status("UNDER_REVIEW", timeout=credit_check_timeout * 1000)
    expect(page.unread_count).to_have_text("1")
    expect(page.page.get_by_test_id("credit-score")).to_have_text("780 (excellent)")


@pytest.mark.story("US-06")
def test_submit_explains_why_an_application_is_not_eligible(customer_page, customer):
    loan = workflows.create_draft(customer.api, monthly_income=30_000, amount=500_000, tenure_months=12)
    workflows.upload_pan_card(customer.api, loan["id"])
    page = LoanPage(customer_page).open_loan(loan["id"])

    page.submit_application()

    expect(page.flash).to_have_text(
        "This application does not meet the eligibility rules: the EMI would be more than half of the monthly income."
    )
    page.expect_status("DRAFT")


@pytest.mark.story("US-05", "US-06")
def test_submit_without_a_pan_card_is_explained(customer_page, customer):
    loan = workflows.create_draft(customer.api)
    page = LoanPage(customer_page).open_loan(loan["id"])

    page.submit_application()

    expect(page.flash).to_have_text("Upload your PAN card before submitting: A PAN card is required.")
    page.expect_status("DRAFT")


@pytest.mark.story("US-05")
def test_upload_of_a_disguised_executable_is_refused(customer_page, customer):
    loan = workflows.create_draft(customer.api)
    page = LoanPage(customer_page).open_loan(loan["id"])

    page.upload("Income proof", "payslip.pdf", files.windows_executable(), "application/pdf")

    expect(page.flash).to_have_text("Only PDF, PNG and JPEG files are accepted")
    expect(page.documents).to_have_count(0)


@pytest.mark.story("US-11")
def test_customer_cancels_a_draft_after_confirming(customer_page, customer):
    loan = workflows.create_draft(customer.api)
    page = LoanPage(customer_page).open_loan(loan["id"])

    page.cancel_application()

    page.expect_status("CANCELLED")
    expect(page.flash).to_have_text(f"Application {loan['reference']} was cancelled.")
    LoansPage(customer_page).open()
    expect(LoansPage(customer_page).row(loan["reference"]).get_by_text("Cancelled")).to_be_visible()
