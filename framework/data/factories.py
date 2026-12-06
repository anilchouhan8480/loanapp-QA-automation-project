"""Test data factories. Every customer is unique, so tests can run in parallel without sharing state."""

from __future__ import annotations

import random
import re
import string
import uuid
from datetime import date, timedelta

from faker import Faker

fake = Faker("en_IN")
_NAME_RE = re.compile(r"[A-Za-z][A-Za-z .'-]{1,99}")


def unique_email(prefix: str = "customer") -> str:
    return f"{prefix}.{uuid.uuid4().hex[:12]}@example.com"


def person_name() -> str:
    """A realistic Indian name that also passes the app's name rule (letters, spaces, . ' -)."""
    for _ in range(10):
        name = fake.name()
        if _NAME_RE.fullmatch(name):
            return name
    return f"{fake.first_name()} {fake.last_name()}"


def mobile_number() -> str:
    return random.choice("6789") + "".join(random.choices(string.digits, k=9))


def strong_password() -> str:
    return f"Qa{uuid.uuid4().hex[:8]}#7"


def years_ago(today: date, years: int) -> date:
    """Same calendar day `years` back; 29 Feb falls back to 28 Feb in non-leap years."""
    try:
        return today.replace(year=today.year - years)
    except ValueError:
        return today.replace(year=today.year - years, day=28)


def birth_date_for_age(age: int, today: date, *, birthday_in_days: int | None = None) -> date:
    """Date of birth for someone who is exactly `age` today.

    birthday_in_days=1 -> the next birthday is tomorrow (still `age`, turning age+1 tomorrow).
    """
    if birthday_in_days is None:
        return years_ago(today, age)
    return years_ago(today + timedelta(days=birthday_in_days), age + 1)


def pan_with_score(score: int, *, holder: str = "P") -> str:
    """A valid PAN whose mock bureau score is exactly `score` (bureau: 300 + digits % 601)."""
    if not 300 <= score <= 900:
        raise ValueError("Bureau scores run from 300 to 900")
    letters = "".join(random.choices(string.ascii_uppercase, k=3))
    fifth, last = random.choice(string.ascii_uppercase), random.choice(string.ascii_uppercase)
    return f"{letters}{holder}{fifth}{score - 300:04d}{last}"


def customer_profile(today: date, **overrides) -> dict:
    profile = {
        "email": unique_email(),
        "password": strong_password(),
        "full_name": person_name(),
        "date_of_birth": birth_date_for_age(random.randint(25, 55), today).isoformat(),
        "phone": mobile_number(),
    }
    return {**profile, **overrides}


def loan_request(**overrides) -> dict:
    """A draft that passes every rule: personal loan, good score, EMI well under half the income."""
    request = {
        "product": "PERSONAL",
        "amount": 200_000,
        "tenure_months": 24,
        "monthly_income": 80_000,
        "employment_type": "SALARIED",
        "pan": pan_with_score(780),
    }
    return {**request, **overrides}
