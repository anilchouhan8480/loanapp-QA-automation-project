"""Accessibility (US-16): every page is scanned with axe-core against WCAG 2.1 A and AA rules."""

from __future__ import annotations

import json

import allure
import pytest
from axe_playwright_python.sync_playwright import Axe

from framework import workflows

pytestmark = [pytest.mark.ui, allure.feature("Accessibility"), pytest.mark.story("US-16")]

WCAG_RULES = {"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}}
axe = Axe()


def assert_accessible(page, name: str) -> None:
    violations = axe.run(page, options=WCAG_RULES).response["violations"]
    allure.attach(json.dumps(violations, indent=2), name=f"axe: {name}", attachment_type=allure.attachment_type.JSON)
    summary = [
        f"{v['id']} ({v['impact']}): {v['help']} -> {[node['target'] for node in v['nodes']][:3]}" for v in violations
    ]
    assert not violations, f"{name} has accessibility violations:\n" + "\n".join(summary)


@pytest.mark.parametrize(
    "path",
    [
        "/login",
        "/register",
        "/emi-calculator",
        "/emi-calculator?product=VEHICLE&amount=800000&tenure_months=60",
        "/emi-calculator?product=PERSONAL&amount=5&tenure_months=999",
    ],
    ids=["login", "register", "calculator", "calculator-result", "calculator-errors"],
)
def test_public_pages(page, path):
    page.goto(path)
    assert_accessible(page, path)


@pytest.mark.parametrize("path", ["/loans", "/loans/new", "/notifications"])
def test_customer_pages(customer_page, path):
    customer_page.goto(path)
    assert_accessible(customer_page, path)


def test_apply_form_with_validation_errors(customer_page):
    customer_page.goto("/loans/new")
    customer_page.get_by_role("button", name="Save draft").click()
    customer_page.get_by_test_id("form-error").wait_for()

    assert_accessible(customer_page, "apply form with errors")


def test_approved_loan_with_schedule(customer, customer_page, officer_api, manager_api, credit_check_timeout):
    loan = workflows.approved(customer.api, officer_api, manager_api, timeout=credit_check_timeout)
    customer_page.goto(f"/loans/{loan['id']}")

    assert_accessible(customer_page, "approved loan page")


@pytest.mark.parametrize("path", ["/queue", "/dashboard"])
def test_manager_pages(manager_page, path):
    manager_page.goto(path)
    assert_accessible(manager_page, path)


def test_review_page_for_officer(officer_page, customer, credit_check_timeout):
    loan = workflows.under_review(customer.api, timeout=credit_check_timeout)
    officer_page.goto(f"/loans/{loan['id']}")

    assert_accessible(officer_page, "officer review page")
