"""Independent test oracles for EMI and the repayment schedule.

The app computes with Decimal. The oracle uses exact fractions (fractions.Fraction), so rounding
mistakes in the app can't hide behind the same rounding mistakes in the test.
"""

from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

PRODUCT_RATES = {"PERSONAL": Fraction(1350, 100), "VEHICLE": Fraction(925, 100), "EDUCATION": Fraction(1050, 100)}
PRODUCT_LIMITS = {  # amount in rupees, tenure in months
    "PERSONAL": {"amount": (10_000, 500_000), "tenure": (6, 60)},
    "VEHICLE": {"amount": (50_000, 1_500_000), "tenure": (12, 84)},
    "EDUCATION": {"amount": (25_000, 1_000_000), "tenure": (12, 120)},
}


def round_half_up(value: Fraction) -> int:
    return math.floor(value + Fraction(1, 2))


def emi_paise(principal_paise: int, annual_rate_percent: Fraction | int | str, months: int) -> int:
    """EMI = P*r*(1+r)^n / ((1+r)^n - 1), r = annual rate / 12 / 100, rounded half-up to the paisa."""
    r = Fraction(annual_rate_percent) / 1200
    if r == 0:
        return round_half_up(Fraction(principal_paise, months))
    growth = (1 + r) ** months
    return round_half_up(principal_paise * r * growth / (growth - 1))


@dataclass(frozen=True)
class Installment:
    number: int
    due_date: date | None
    payment: int  # paise
    principal: int
    interest: int
    balance: int


def add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def schedule(
    principal_paise: int, annual_rate_percent: Fraction | int | str, months: int, start: date | None = None
) -> list[Installment]:
    """Reducing-balance schedule; interest each month on the remaining balance, last row clears it."""
    r = Fraction(annual_rate_percent) / 1200
    emi = emi_paise(principal_paise, annual_rate_percent, months)
    balance = principal_paise
    rows = []
    for number in range(1, months + 1):
        interest = round_half_up(balance * r)
        principal = balance if number == months else emi - interest
        balance -= principal
        due = add_months(start, number) if start else None
        rows.append(Installment(number, due, principal + interest, principal, interest, balance))
    return rows
