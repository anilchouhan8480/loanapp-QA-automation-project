"""The EMI oracle is checked against well-known textbook values before it is trusted to judge the app."""

from __future__ import annotations

from datetime import date
from fractions import Fraction

import pytest

from framework import oracles


@pytest.mark.parametrize(
    ("principal_rupees", "annual_rate", "months", "expected_paise"),
    [
        pytest.param(100_000, 12, 12, 888_488, id="1-lakh-at-12pct-for-1-year"),
        pytest.param(1_000_000, 10, 240, 965_022, id="10-lakh-at-10pct-for-20-years"),
        pytest.param(120_000, 0, 12, 1_000_000, id="zero-interest-is-plain-division"),
    ],
)
def test_emi_oracle_matches_textbook_values(principal_rupees, annual_rate, months, expected_paise):
    assert oracles.emi_paise(principal_rupees * 100, annual_rate, months) == expected_paise


def test_round_half_up_rounds_halves_away_from_zero():
    assert oracles.round_half_up(Fraction(5, 2)) == 3
    assert oracles.round_half_up(Fraction(249, 100)) == 2


@pytest.mark.parametrize(
    ("principal_rupees", "rate", "months"),
    [(300_000, Fraction(27, 2), 36), (25_000, Fraction(21, 2), 12), (1_500_000, Fraction(37, 4), 84)],
)
def test_schedule_oracle_pays_off_the_loan_exactly(principal_rupees, rate, months):
    rows = oracles.schedule(principal_rupees * 100, rate, months)
    emi = oracles.emi_paise(principal_rupees * 100, rate, months)
    assert len(rows) == months
    assert sum(row.principal for row in rows) == principal_rupees * 100
    assert rows[-1].balance == 0
    assert all(row.payment == emi for row in rows[:-1])
    assert abs(rows[-1].payment - emi) < months  # rounding drift absorbed by the last installment is tiny


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (date(2027, 1, 31), 1, date(2027, 2, 28)),
        (date(2028, 1, 31), 1, date(2028, 2, 29)),
        (date(2027, 1, 31), 2, date(2027, 3, 31)),
        (date(2027, 12, 15), 1, date(2028, 1, 15)),
    ],
    ids=["month-end-clamped", "leap-year", "back-to-31st", "year-rollover"],
)
def test_add_months_clamps_to_month_end(start, months, expected):
    assert oracles.add_months(start, months) == expected
