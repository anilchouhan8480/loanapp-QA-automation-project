"""Demo data, created on first start: staff accounts, customers and loans in every interesting status."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import services
from .models import User, utcnow
from .schemas import LoanIn
from .security import hash_password

STAFF = (
    ("officer@loanpath.test", "Priya Sharma", "OFFICER", "Officer@123"),
    ("manager@loanpath.test", "Arjun Mehta", "MANAGER", "Manager@123"),
)
CUSTOMERS = (
    ("rahul.verma@example.com", "Rahul Verma", date(1990, 5, 14), "9876543210"),
    ("sneha.iyer@example.com", "Sneha Iyer", date(1995, 11, 2), "9123456780"),
    ("vikram.singh@example.com", "Vikram Singh", date(1988, 2, 20), "9988776655"),
)
CUSTOMER_PASSWORD = "Customer@123"
DEMO_PDF = b"%PDF-1.4\n% LoanPath demo document\n%%EOF\n"


def _user(
    session: Session,
    email: str,
    name: str,
    role: str,
    password: str,
    birth_date: date | None = None,
    phone: str | None = None,
) -> User:
    user = User(
        email=email,
        full_name=name,
        role=role,
        password_hash=hash_password(password),
        date_of_birth=birth_date,
        phone=phone,
        created_at=utcnow(),
    )
    session.add(user)
    session.commit()
    return user


def _application(
    session: Session,
    customer: User,
    product: str,
    amount: int,
    tenure: int,
    income: int,
    employment: str,
    pan: str,
    *,
    submit: bool = True,
):
    loan = services.create_loan(
        session,
        customer,
        LoanIn(
            product=product,
            amount=amount,
            tenure_months=tenure,
            monthly_income=income,
            employment_type=employment,
            pan=pan,
        ),
    )
    if not submit:
        return loan
    services.add_document(session, customer, loan.id, "PAN_CARD", "pan-card.pdf", DEMO_PDF)
    services.submit_loan(session, customer, loan.id, utcnow().date())
    services.run_credit_check(loan.id, loan.reference)
    return loan


def seed_if_empty(session: Session) -> bool:
    if session.scalar(select(User.id).limit(1)) is not None:
        return False
    officer, manager = (_user(session, *staff) for staff in STAFF)
    rahul, sneha, vikram = (
        _user(session, email, name, "CUSTOMER", CUSTOMER_PASSWORD, birth_date, phone)
        for email, name, birth_date, phone in CUSTOMERS
    )

    approved = _application(session, rahul, "PERSONAL", 300_000, 36, 85_000, "SALARIED", "ABCPV0480K")
    services.act_on_loan(session, officer, approved.id, "recommend", "Stable salary and an excellent score.")
    services.act_on_loan(session, manager, approved.id, "approve", "Approved as recommended.")

    pending = _application(session, rahul, "VEHICLE", 800_000, 60, 85_000, "SALARIED", "ABCPV0480K")
    services.act_on_loan(session, officer, pending.id, "recommend", "Vehicle quotation verified.")

    _application(session, sneha, "EDUCATION", 600_000, 84, 60_000, "SALARIED", "XYZPI0420Q")

    rejected = _application(session, sneha, "PERSONAL", 150_000, 24, 60_000, "SALARIED", "XYZPI0420Q")
    services.act_on_loan(session, officer, rejected.id, "reject", "Income proof does not match the declared salary.")

    _application(session, vikram, "PERSONAL", 200_000, 24, 45_000, "SELF_EMPLOYED", "LMNPS0100T")  # score 400
    _application(session, rahul, "PERSONAL", 50_000, 12, 85_000, "SALARIED", "ABCPV0480K", submit=False)
    return True
