"""Tokens, sessions, HTTP security headers and redirects."""

from __future__ import annotations

import base64
import json

import allure
import pytest
import requests

from framework.api.client import expect_status
from framework.api.loanpath import LoanPathApi

pytestmark = [allure.feature("Sessions and headers"), pytest.mark.story("US-02")]


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


@pytest.fixture
def valid_token(anon_api, customer) -> str:
    return anon_api.token_for(customer.email, customer.password)


def test_token_with_a_changed_payload_is_refused(settings, valid_token, customer):
    header, _, signature = valid_token.split(".")
    forged_payload = _b64({"sub": "1", "role": "MANAGER", "exp": 4_102_444_800})  # someone else, as a manager

    response = LoanPathApi(settings.base_url, token=f"{header}.{forged_payload}.{signature}").me()

    expect_status(response, 401)


def test_unsigned_alg_none_token_is_refused(settings, customer):
    token = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64({'sub': str(customer.id), 'exp': 4_102_444_800})}."

    expect_status(LoanPathApi(settings.base_url, token=token).me(), 401)


@pytest.mark.parametrize("token", ["garbage", "a.b.c", ""], ids=["garbage", "three-dots", "empty"])
def test_malformed_tokens_are_refused(settings, token):
    response = requests.get(f"{settings.base_url}/api/me", headers={"Authorization": f"Bearer {token}"}, timeout=10)

    assert response.status_code == 401


def test_session_cookie_is_http_only_and_same_site(settings, customer):
    response = requests.post(
        f"{settings.base_url}/login",
        allow_redirects=False,
        timeout=10,
        data={"email": customer.email, "password": customer.password},
    )

    assert response.status_code == 303
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith("lp_session=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie


@pytest.mark.parametrize("path", ["/login", "/api/products", "/static/app.js", "/emi-calculator"])
def test_security_headers_are_set(settings, path):
    headers = requests.get(f"{settings.base_url}{path}", timeout=10).headers

    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "same-origin"
    csp = headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp


def test_api_responses_are_not_cached(customer_api):
    assert customer_api.me().headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    ("next_url", "expected_location"),
    [
        pytest.param("/loans/new", "/loans/new", id="local-path-kept"),
        pytest.param("//evil.example/phish", "/loans", id="protocol-relative-blocked"),
        pytest.param("https://evil.example", "/loans", id="absolute-url-blocked"),
        pytest.param("/\\evil.example", "/loans", id="backslash-trick-blocked"),
    ],
)
def test_login_never_redirects_off_site(settings, customer, next_url, expected_location):
    response = requests.post(
        f"{settings.base_url}/login",
        allow_redirects=False,
        timeout=10,
        data={"email": customer.email, "password": customer.password, "next": next_url},
    )

    assert response.status_code == 303
    assert response.headers["Location"] == expected_location
