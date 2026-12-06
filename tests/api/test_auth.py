"""Accounts and sign-in (US-01, US-02)."""

from __future__ import annotations

import allure
import pytest

from framework.api.client import expect_status
from framework.api.loanpath import LoanPathApi
from framework.contracts import assert_schema
from framework.data import factories

pytestmark = allure.feature("Accounts and sign-in")


@pytest.mark.smoke
@pytest.mark.story("US-01")
def test_register_creates_a_customer_account(anon_api, server_today):
    profile = factories.customer_profile(server_today)

    body = expect_status(anon_api.register(profile), 201).json()

    assert_schema(body, "user")
    assert body["email"] == profile["email"]
    assert body["role"] == "CUSTOMER"
    assert "password" not in body
    assert "password_hash" not in body


@pytest.mark.story("US-01")
def test_email_is_unique_ignoring_case(anon_api, server_today):
    profile = factories.customer_profile(server_today)
    expect_status(anon_api.register(profile), 201)

    response = expect_status(anon_api.register({**profile, "email": profile["email"].upper()}), 409)

    assert response.json()["error"]["code"] == "EMAIL_TAKEN"


@pytest.mark.story("US-01")
@pytest.mark.parametrize(
    ("change", "field"),
    [
        pytest.param({"email": "not-an-email"}, "email", id="email-without-at"),
        pytest.param({"email": "a@b"}, "email", id="email-without-domain"),
        pytest.param({"password": "alllowercase1"}, "password", id="password-no-uppercase"),
        pytest.param({"password": "NoDigitsHere"}, "password", id="password-no-digit"),
        pytest.param({"full_name": "R2-D2"}, "full_name", id="name-with-digits"),
        pytest.param({"full_name": "A"}, "full_name", id="name-one-letter"),
        pytest.param({"phone": "5123456789"}, "phone", id="phone-starts-with-5"),
        pytest.param({"phone": "98765"}, "phone", id="phone-too-short"),
        pytest.param({"date_of_birth": "2999-01-01"}, "date_of_birth", id="birth-date-in-future"),
        pytest.param({"date_of_birth": "1899-12-31"}, "date_of_birth", id="birth-date-before-1900"),
        pytest.param({"date_of_birth": "31-12-1990"}, "date_of_birth", id="birth-date-wrong-format"),
    ],
)
def test_register_rejects_invalid_input(anon_api, server_today, change, field):
    profile = {**factories.customer_profile(server_today), **change}

    body = expect_status(anon_api.register(profile), 422).json()

    assert_schema(body, "error")
    assert field in {error["field"] for error in body["error"]["fields"]}


@pytest.mark.story("US-01")
@pytest.mark.parametrize(("length", "status"), [(7, 422), (8, 201), (64, 201), (65, 422)])
def test_password_length_limits_are_8_to_64(anon_api, server_today, length, status):
    password = ("Aa1" + "x" * length)[:length]
    expect_status(anon_api.register(factories.customer_profile(server_today, password=password)), status)


@pytest.mark.story("US-01")
def test_phone_is_optional(anon_api, server_today):
    profile = factories.customer_profile(server_today)
    del profile["phone"]
    assert expect_status(anon_api.register(profile), 201).json()["phone"] is None


@pytest.mark.smoke
@pytest.mark.story("US-02")
def test_login_returns_a_working_bearer_token(anon_api, customer):
    body = expect_status(anon_api.login(customer.email, customer.password), 200).json()

    assert_schema(body, "token")
    assert body["expires_in"] == 3600
    me = LoanPathApi(anon_api.base_url, token=body["access_token"]).me()
    assert expect_status(me, 200).json()["email"] == customer.email


@pytest.mark.story("US-02")
def test_login_email_is_case_insensitive(anon_api, customer):
    expect_status(anon_api.login(customer.email.upper(), customer.password), 200)


@pytest.mark.story("US-02")
def test_wrong_password_and_unknown_email_get_the_same_answer(anon_api, customer):
    wrong_password = expect_status(anon_api.login(customer.email, "Wrong@1234"), 401).json()
    unknown_email = expect_status(anon_api.login(factories.unique_email(), "Wrong@1234"), 401).json()

    # Identical responses: an attacker can't use the login form to find out who has an account.
    assert wrong_password == unknown_email
    assert wrong_password["error"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.story("US-02")
def test_account_locks_after_five_failed_attempts(anon_api, customer):
    for _ in range(5):
        expect_status(anon_api.login(customer.email, "Wrong@1234"), 401)

    locked = expect_status(anon_api.login(customer.email, customer.password), 429)

    assert locked.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"


@pytest.mark.story("US-02")
def test_successful_login_resets_the_failure_count(anon_api, customer):
    for _ in range(4):
        expect_status(anon_api.login(customer.email, "Wrong@1234"), 401)
    expect_status(anon_api.login(customer.email, customer.password), 200)
    for _ in range(4):
        expect_status(anon_api.login(customer.email, "Wrong@1234"), 401)

    expect_status(anon_api.login(customer.email, customer.password), 200)
