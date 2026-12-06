"""EMI calculator (US-03): reference values, an independent oracle and boundary-value analysis."""

from __future__ import annotations

import csv
import random
from decimal import Decimal
from pathlib import Path

import allure
import pytest

from framework import oracles
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.money import paise_to_rupees, to_decimal

pytestmark = [allure.feature("EMI calculator"), pytest.mark.story("US-03")]

CASES_FILE = Path(__file__).parents[1] / "data" / "emi_cases.csv"
REFERENCE_CASES = list(csv.DictReader(CASES_FILE.open(encoding="utf-8")))


@pytest.mark.parametrize(
    "case", REFERENCE_CASES, ids=[f"{c['product']}-{c['amount']}-{c['tenure_months']}m" for c in REFERENCE_CASES]
)
def test_emi_matches_reference_table(anon_api, case):
    body = expect_status(anon_api.emi(case["product"], case["amount"], case["tenure_months"]), 200).json()

    assert_schema(body, "emi")
    assert to_decimal(body["emi"]) == Decimal(case["expected_emi"])
    assert to_decimal(body["total_payable"]) == Decimal(case["expected_total_payable"])


def _random_quotes(count: int, seed: int = 2024) -> list[tuple[str, int, int]]:
    rng = random.Random(seed)  # fixed seed: the same "random" cases on every run, so failures reproduce
    quotes = []
    for _ in range(count):
        product = rng.choice(list(oracles.PRODUCT_LIMITS))
        (low, high), (shortest, longest) = (
            oracles.PRODUCT_LIMITS[product]["amount"],
            oracles.PRODUCT_LIMITS[product]["tenure"],
        )
        quotes.append((product, rng.randint(low, high), rng.randint(shortest, longest)))
    return quotes


@pytest.mark.parametrize(("product", "amount", "tenure"), _random_quotes(25))
def test_emi_and_totals_match_the_oracle(anon_api, product, amount, tenure):
    body = expect_status(anon_api.emi(product, amount, tenure), 200).json()

    rate = oracles.PRODUCT_RATES[product]
    expected_emi = oracles.emi_paise(amount * 100, rate, tenure)
    expected_total = sum(row.payment for row in oracles.schedule(amount * 100, rate, tenure))
    assert to_decimal(body["emi"]) == paise_to_rupees(expected_emi)
    assert to_decimal(body["total_payable"]) == paise_to_rupees(expected_total)
    assert to_decimal(body["total_interest"]) == paise_to_rupees(expected_total - amount * 100)
    assert to_decimal(body["annual_rate"]) == Decimal(rate.numerator) / rate.denominator


def _boundaries() -> list:
    cases = []
    for product, limits in oracles.PRODUCT_LIMITS.items():
        (low, high), (shortest, longest) = limits["amount"], limits["tenure"]
        cases += [
            pytest.param(product, low - 1, shortest, 422, "amount", id=f"{product}-amount-below-min"),
            pytest.param(product, low, shortest, 200, None, id=f"{product}-amount-at-min"),
            pytest.param(product, high, longest, 200, None, id=f"{product}-amount-at-max"),
            pytest.param(product, high + 1, longest, 422, "amount", id=f"{product}-amount-above-max"),
            pytest.param(product, low, shortest - 1, 422, "tenure_months", id=f"{product}-tenure-below-min"),
            pytest.param(product, low, longest, 200, None, id=f"{product}-tenure-at-max"),
            pytest.param(product, low, longest + 1, 422, "tenure_months", id=f"{product}-tenure-above-max"),
        ]
    return cases


@pytest.mark.parametrize(("product", "amount", "tenure", "status", "field"), _boundaries())
def test_product_limits_are_inclusive(anon_api, product, amount, tenure, status, field):
    response = expect_status(anon_api.emi(product, amount, tenure), status)

    if field:
        assert_schema(response.json(), "error")
        assert field in {error["field"] for error in response.json()["error"]["fields"]}


@pytest.mark.parametrize(
    ("product", "amount", "tenure", "field"),
    [
        pytest.param("GOLD", 50_000, 12, "product", id="unknown-product"),
        pytest.param("PERSONAL", "fifty", 12, "amount", id="amount-not-a-number"),
        pytest.param("PERSONAL", 50_000.5, 12, "amount", id="amount-with-paise"),
        pytest.param("PERSONAL", -50_000, 12, "amount", id="negative-amount"),
        pytest.param("PERSONAL", 50_000, 0, "tenure_months", id="zero-tenure"),
    ],
)
def test_invalid_quote_requests_are_rejected(anon_api, product, amount, tenure, field):
    body = expect_status(anon_api.emi(product, amount, tenure), 422).json()

    assert_schema(body, "error")
    assert field in {error["field"] for error in body["error"]["fields"]}


def test_products_endpoint_publishes_limits_and_rates(anon_api):
    products = expect_status(anon_api.products(), 200).json()

    assert_schema(products, "products")
    published = {p["code"]: p for p in products}
    for code, limits in oracles.PRODUCT_LIMITS.items():
        assert (published[code]["min_amount"], published[code]["max_amount"]) == limits["amount"]
        assert (published[code]["min_tenure_months"], published[code]["max_tenure_months"]) == limits["tenure"]
        rate = oracles.PRODUCT_RATES[code]
        assert to_decimal(published[code]["annual_rate"]) == Decimal(rate.numerator) / rate.denominator
