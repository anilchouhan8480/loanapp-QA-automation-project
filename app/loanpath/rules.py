"""Pure business rules: products, EMI, repayment schedule, eligibility, PAN and credit bands.

Nothing here touches the database, so every rule can be reasoned about (and tested) on its own.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import bugs


@dataclass(frozen=True)
class Product:
    code: str
    name: str
    min_amount: int  # rupees
    max_amount: int
    min_tenure: int  # months
    max_tenure: int
    rate_bps: int  # annual interest rate in basis points (1350 = 13.50%)


PRODUCTS: dict[str, Product] = {
    "PERSONAL": Product("PERSONAL", "Personal Loan", 10_000, 500_000, 6, 60, 1350),
    "VEHICLE": Product("VEHICLE", "Vehicle Loan", 50_000, 1_500_000, 12, 84, 925),
    "EDUCATION": Product("EDUCATION", "Education Loan", 25_000, 1_000_000, 12, 120, 1050),
}

EMPLOYMENT_TYPES = ("SALARIED", "SELF_EMPLOYED")
MIN_MONTHLY_INCOME = {"SALARIED": 25_000, "SELF_EMPLOYED": 40_000}  # rupees
MIN_AGE, MAX_AGE = 21, 60
MIN_CREDIT_SCORE = 650
PAN_RE = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")


def group_indian(number: int) -> str:
    """1500000 -> '15,00,000' (Indian digit grouping)."""
    digits = str(abs(number))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join([*groups, tail])
    return ("-" if number < 0 else "") + digits


def format_inr(paise: int) -> str:
    """115050800 -> '₹11,50,508.00'."""
    sign = "-" if paise < 0 else ""
    rupees, rest = divmod(abs(paise), 100)
    return f"{sign}₹{group_indian(rupees)}.{rest:02d}"


def validate_terms(product_code: str, amount: int, tenure_months: int) -> dict[str, str]:
    """Return field errors for the loan terms (empty when they are valid)."""
    product = PRODUCTS.get(product_code)
    if product is None:
        return {"product": f"Choose one of: {', '.join(PRODUCTS)}"}
    errors = {}
    if not product.min_amount <= amount <= product.max_amount:
        errors["amount"] = (
            f"{product.name} amount must be between ₹{group_indian(product.min_amount)} "
            f"and ₹{group_indian(product.max_amount)}"
        )
    max_ok = (
        tenure_months < product.max_tenure
        if bugs.active("tenure_max_exclusive")
        else (tenure_months <= product.max_tenure)
    )
    if not (product.min_tenure <= tenure_months and max_ok):
        errors["tenure_months"] = (
            f"{product.name} tenure must be between {product.min_tenure} and {product.max_tenure} months"
        )
    return errors


def monthly_rate(rate_bps: int) -> Decimal:
    return Decimal(rate_bps) / Decimal(120_000)


def emi_paise(principal_paise: int, rate_bps: int, months: int) -> int:
    """Equated monthly installment, rounded half-up to the paisa."""
    r = monthly_rate(rate_bps)
    if r == 0:
        exact = Decimal(principal_paise) / months
    else:
        factor = (1 + r) ** months
        exact = Decimal(principal_paise) * r * factor / (factor - 1)
    if bugs.active("emi_rounding"):
        return int(exact / 100) * 100
    return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def add_months(start: date, months: int) -> date:
    """Same day `months` later, clamped to the month's last day (31 Jan + 1 -> 28/29 Feb)."""
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True)
class ScheduleRow:
    number: int
    due_date: date
    payment_paise: int
    principal_paise: int
    interest_paise: int
    balance_paise: int


def build_schedule(principal_paise: int, rate_bps: int, months: int, start: date) -> list[ScheduleRow]:
    """Reducing-balance schedule. The last installment absorbs rounding so the balance ends at 0."""
    emi = emi_paise(principal_paise, rate_bps, months)
    r = monthly_rate(rate_bps)
    balance = principal_paise
    rows = []
    count = months - 1 if bugs.active("schedule_short") else months
    for number in range(1, count + 1):
        interest = int((Decimal(balance) * r).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        principal = balance if number == months else emi - interest
        balance -= principal
        rows.append(ScheduleRow(number, add_months(start, number), principal + interest, principal, interest, balance))
    return rows


def age_on(date_of_birth: date, today: date) -> int:
    if bugs.active("age_by_year_only"):
        return today.year - date_of_birth.year
    had_birthday = (today.month, today.day) >= (date_of_birth.month, date_of_birth.day)
    return today.year - date_of_birth.year - (0 if had_birthday else 1)


def eligibility_reasons(*, age: int, employment_type: str, monthly_income_paise: int, emi: int) -> list[str]:
    reasons = []
    if not MIN_AGE <= age <= MAX_AGE:
        reasons.append("AGE_OUT_OF_RANGE")
    if monthly_income_paise < MIN_MONTHLY_INCOME[employment_type] * 100:
        reasons.append("INCOME_BELOW_MINIMUM")
    if emi * 2 > monthly_income_paise:
        reasons.append("EMI_ABOVE_HALF_OF_INCOME")
    return reasons


def pan_error(pan: str) -> str | None:
    if not PAN_RE.fullmatch(pan):
        return "PAN must be 5 letters, 4 digits and 1 letter, like ABCPE1234F"
    if pan[3] != "P" and not bugs.active("pan_any_holder"):
        return "Only an individual's PAN (4th character P) can be used"
    return None


def credit_score(pan: str) -> int:
    """Deterministic mock bureau score between 300 and 900, driven by the PAN's 4 digits."""
    return 300 + int(pan[5:9]) % 601


def credit_band(score: int) -> str:
    if score >= 750:
        return "EXCELLENT"
    if score >= 700:
        return "GOOD"
    if score >= MIN_CREDIT_SCORE:
        return "FAIR"
    return "POOR"
