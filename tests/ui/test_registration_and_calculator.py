"""Registration form (US-01) and EMI calculator page (US-03)."""

from __future__ import annotations

import re

import allure
import pytest
from playwright.sync_api import expect

from framework import oracles
from framework.data import factories
from framework.money import format_inr, paise_to_rupees
from framework.pages import EmiCalculatorPage, RegisterPage


@allure.feature("Registration (UI)")
@pytest.mark.story("US-01")
def test_visitor_registers_and_is_signed_in(page, server_today):
    profile = factories.customer_profile(server_today)

    RegisterPage(page).open().register(profile)

    expect(page).to_have_url(re.compile(r"/loans$"))
    expect(page.get_by_test_id("flash")).to_have_text(f"Welcome, {profile['full_name']}! Your account is ready.")


@allure.feature("Registration (UI)")
@pytest.mark.story("US-01")
def test_registration_errors_appear_next_to_the_fields(page, server_today):
    register = RegisterPage(page).open()

    register.register(factories.customer_profile(server_today, email="not-an-email"), confirm_password="Different@123")

    expect(register.field_error("email")).to_have_text("Enter a valid email address")
    expect(register.field_error("confirm_password")).to_have_text("The passwords do not match")
    expect(page.get_by_label("Email")).to_have_attribute("aria-invalid", "true")


@allure.feature("EMI calculator (UI)")
@pytest.mark.story("US-03")
@pytest.mark.parametrize(
    ("product", "amount", "tenure"),
    [("PERSONAL", 250_000, 24), ("VEHICLE", 800_000, 60), ("EDUCATION", 1_000_000, 120)],
)
def test_calculator_shows_the_oracles_figures(page, product, amount, tenure):
    rate = oracles.PRODUCT_RATES[product]
    total = sum(row.payment for row in oracles.schedule(amount * 100, rate, tenure))
    calculator = EmiCalculatorPage(page).open()

    calculator.calculate(product, amount, tenure)

    expect(calculator.emi_result).to_have_text(
        format_inr(paise_to_rupees(oracles.emi_paise(amount * 100, rate, tenure)))
    )
    expect(page.get_by_test_id("emi-total-payable")).to_have_text(format_inr(paise_to_rupees(total)))


@allure.feature("EMI calculator (UI)")
@pytest.mark.story("US-03")
def test_calculator_explains_a_tenure_outside_the_limits(page):
    calculator = EmiCalculatorPage(page).open()

    calculator.calculate("PERSONAL", 100_000, 61)

    expect(calculator.field_error("tenure_months")).to_have_text("Personal Loan tenure must be between 6 and 60 months")
    expect(calculator.emi_result).to_have_count(0)
