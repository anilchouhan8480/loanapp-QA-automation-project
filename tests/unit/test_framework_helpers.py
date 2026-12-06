"""Self-tests for the framework's data factories, money parsing, waits and contracts."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

import pytest

from framework import contracts, money
from framework.data import factories, files
from framework.waits import wait_until

TODAY = date(2026, 12, 4)


def age_on(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


@pytest.mark.parametrize("score", [300, 649, 650, 750, 900])
def test_pan_with_score_produces_valid_pan_with_that_score(score):
    pan = factories.pan_with_score(score)
    assert re.fullmatch(r"[A-Z]{3}P[A-Z][0-9]{4}[A-Z]", pan)
    assert 300 + int(pan[5:9]) % 601 == score  # the bureau's documented scoring rule


def test_pan_with_score_can_build_company_pans():
    assert factories.pan_with_score(700, holder="C")[3] == "C"


def test_pan_with_score_rejects_impossible_scores():
    with pytest.raises(ValueError, match="300 to 900"):
        factories.pan_with_score(901)


@pytest.mark.parametrize(
    ("age", "birthday_in_days", "expected_age_today", "expected_age_tomorrow"),
    [(21, None, 21, 21), (20, 1, 20, 21), (60, 1, 60, 61), (61, None, 61, 61)],
    ids=["turned-21-today", "turns-21-tomorrow", "turns-61-tomorrow", "turned-61-today"],
)
def test_birth_date_for_age_hits_exact_boundaries(age, birthday_in_days, expected_age_today, expected_age_tomorrow):
    birth = factories.birth_date_for_age(age, TODAY, birthday_in_days=birthday_in_days)
    assert age_on(birth, TODAY) == expected_age_today
    assert age_on(birth, date(2026, 12, 5)) == expected_age_tomorrow


def test_years_ago_handles_leap_day():
    assert factories.years_ago(date(2028, 2, 29), 1) == date(2027, 2, 28)


def test_customer_emails_are_unique():
    emails = {factories.unique_email() for _ in range(2000)}
    assert len(emails) == 2000


def test_generated_names_pass_the_apps_name_rule():
    for _ in range(200):
        assert re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,99}", factories.person_name())


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("₹3,00,000.00", "300000.00"),
        ("₹11,504.92 per month", "11504.92"),
        ("₹0.50", "0.50"),
        ("₹15,00,000.00", "1500000.00"),
    ],
)
def test_parse_inr_reads_indian_grouping(text, expected):
    assert money.parse_inr(text) == Decimal(expected)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0.5", "₹0.50"),
        ("999", "₹999.00"),
        ("1000", "₹1,000.00"),
        ("300000", "₹3,00,000.00"),
        ("1500000.25", "₹15,00,000.25"),
        ("123456789", "₹12,34,56,789.00"),
    ],
)
def test_format_inr_uses_indian_grouping(amount, expected):
    assert money.format_inr(Decimal(amount)) == expected


def test_to_decimal_keeps_the_json_text_exact():
    assert money.to_decimal(11504.92) == Decimal("11504.92")
    assert money.paise_to_rupees(1150492) == Decimal("11504.92")


def test_wait_until_returns_the_first_truthy_value():
    values = iter([None, "", "ready"])
    assert wait_until(lambda: next(values), timeout=2, interval=0) == "ready"


def test_wait_until_times_out_with_a_helpful_message():
    with pytest.raises(TimeoutError, match="the moon"):
        wait_until(lambda: None, timeout=0.05, interval=0.01, message="the moon")


def test_sample_files_have_the_right_signatures():
    assert files.pdf().startswith(b"%PDF-")
    assert files.png().startswith(b"\x89PNG\r\n\x1a\n")
    assert files.jpeg().startswith(b"\xff\xd8\xff")
    assert len(files.pdf(size=files.MAX_UPLOAD_BYTES)) == files.MAX_UPLOAD_BYTES


def test_contract_check_reports_the_broken_field():
    emi = {
        "product": "PERSONAL",
        "amount": 1000.0,
        "tenure_months": 6,
        "annual_rate": 13.5,
        "emi": "170.84",
        "total_interest": 25.0,
        "total_payable": 1025.0,
    }
    with pytest.raises(AssertionError, match=r"emi: '170.84' is not of type 'number'"):
        contracts.assert_schema(emi, "emi")


def test_contract_check_requires_timezone_on_timestamps():
    status = {"id": 1, "reference": "LP-2026-000001", "status": "DRAFT", "updated_at": "2026-12-04T10:00:00"}
    with pytest.raises(AssertionError, match="updated_at"):
        contracts.assert_schema(status, "status")
    contracts.assert_schema({**status, "updated_at": "2026-12-04T10:00:00Z"}, "status")
