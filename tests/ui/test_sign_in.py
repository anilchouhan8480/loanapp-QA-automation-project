"""Sign-in and sign-out through the browser (US-02)."""

from __future__ import annotations

import re

import allure
import pytest
from playwright.sync_api import expect

from framework.pages import LoansPage, LoginPage

pytestmark = [allure.feature("Sign-in (UI)"), pytest.mark.story("US-02")]


@pytest.mark.smoke
def test_customer_signs_in_and_lands_on_their_loans(page, customer):
    login = LoginPage(page).open()

    login.sign_in(customer.email, customer.password)

    expect(page).to_have_url(re.compile(r"/loans$"))
    expect(login.signed_in_user).to_have_text(f"{customer.full_name} (Customer)")


def test_loan_officer_lands_on_the_review_queue(page, settings):
    LoginPage(page).open().sign_in(settings.officer_email, settings.officer_password)

    expect(page).to_have_url(re.compile(r"/queue$"))
    expect(page.get_by_role("heading", name="Applications to review")).to_be_visible()


def test_wrong_password_shows_an_error_and_keeps_the_email(page, customer):
    login = LoginPage(page).open()

    login.sign_in(customer.email, "Wrong@1234")

    expect(login.error).to_have_text("Email or password is incorrect")
    expect(page.get_by_label("Email")).to_have_value(customer.email)
    expect(page.get_by_label("Password")).to_have_value("")


def test_protected_page_returns_you_there_after_sign_in(page, customer):
    page.goto("/loans/new")
    expect(page).to_have_url(re.compile(r"/login\?next=/loans/new$"))

    LoginPage(page).sign_in(customer.email, customer.password)

    expect(page).to_have_url(re.compile(r"/loans/new$"))


def test_sign_out_ends_the_session(customer_page):
    loans = LoansPage(customer_page).open()

    loans.sign_out()

    expect(loans.flash).to_have_text("You have signed out.")
    customer_page.goto("/loans")
    expect(customer_page).to_have_url(re.compile(r"/login\?next="))
