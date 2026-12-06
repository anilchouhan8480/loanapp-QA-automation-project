"""Use cases. The JSON API and the web pages both go through these functions, so rules live in one place."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from . import bugs, bureau, rules
from .db import session_scope
from .errors import (
    Conflict,
    Forbidden,
    Invalid,
    NotFound,
    TooLarge,
    TooManyAttempts,
    Unauthorized,
    UnsupportedMedia,
)
from .models import AuditEvent, Document, Installment, Loan, Notification, User, utcnow
from .schemas import LoanIn, RegisterIn, is_clean
from .security import burn_password_check, hash_password, verify_password

STAFF_ROLES = ("OFFICER", "MANAGER")
QUEUE_STATUS = {"OFFICER": "UNDER_REVIEW", "MANAGER": "PENDING_APPROVAL"}
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
DOC_TYPES = ("PAN_CARD", "INCOME_PROOF", "ADDRESS_PROOF")
_SIGNATURES = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)

# (action, current status, role) -> new status. Anything not listed is refused.
_TRANSITIONS = {
    ("submit", "DRAFT", "CUSTOMER"): "SUBMITTED",
    ("cancel", "DRAFT", "CUSTOMER"): "CANCELLED",
    ("cancel", "SUBMITTED", "CUSTOMER"): "CANCELLED",
    ("cancel", "UNDER_REVIEW", "CUSTOMER"): "CANCELLED",
    ("recommend", "UNDER_REVIEW", "OFFICER"): "PENDING_APPROVAL",
    ("reject", "UNDER_REVIEW", "OFFICER"): "REJECTED",
    ("approve", "PENDING_APPROVAL", "MANAGER"): "APPROVED",
    ("reject", "PENDING_APPROVAL", "MANAGER"): "REJECTED",
}
if bugs.active("officer_can_approve"):
    _TRANSITIONS[("approve", "PENDING_APPROVAL", "OFFICER")] = "APPROVED"
if bugs.active("approve_without_recommendation"):
    _TRANSITIONS[("approve", "UNDER_REVIEW", "MANAGER")] = "APPROVED"

ACTIONS = ("submit", "cancel", "recommend", "reject", "approve")
_AUDIT_ACTION = {"cancel": "CANCELLED", "recommend": "RECOMMENDED", "reject": "REJECTED", "approve": "APPROVED"}
_CUSTOMER_MESSAGES = {
    "recommend": "Your application {ref} has been recommended and is waiting for final approval.",
    "reject": "Your application {ref} was not approved.",
    "approve": "Good news! Your application {ref} has been approved. Your repayment schedule is ready.",
}


# ---------------------------------------------------------------- accounts


def register(session: Session, data: RegisterIn) -> User:
    session.commit()  # never hold a database lock while hashing
    password_hash = hash_password(data.password)
    if session.scalar(select(User.id).where(User.email == data.email)):
        raise Conflict(
            "An account with this email already exists",
            code="EMAIL_TAKEN",
            fields={"email": "An account with this email already exists"},
        )
    user = User(
        email=data.email,
        full_name=data.full_name,
        role="CUSTOMER",
        password_hash=password_hash,
        date_of_birth=data.date_of_birth,
        phone=data.phone,
        created_at=utcnow(),
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise Conflict("An account with this email already exists", code="EMAIL_TAKEN") from None
    return user


def login(session: Session, email: str, password: str) -> User:
    invalid = Unauthorized("Email or password is incorrect", code="INVALID_CREDENTIALS")
    if not (is_clean(email) and is_clean(password)):
        raise invalid
    session.commit()
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    session.commit()  # end the read transaction before the slow hash
    if user is None:
        burn_password_check(password)
        raise invalid
    if user.locked_until and user.locked_until > utcnow():
        raise TooManyAttempts("Too many failed sign-in attempts. Try again in 15 minutes.")
    password_ok = verify_password(password, user.password_hash)
    if password_ok and not user.failed_logins and not user.locked_until:
        return user

    session.refresh(user, with_for_update=True)
    now = utcnow()
    if user.locked_until and user.locked_until > now:
        raise TooManyAttempts("Too many failed sign-in attempts. Try again in 15 minutes.")
    if password_ok:
        user.failed_logins, user.locked_until = 0, None
        session.commit()
        return user
    user.failed_logins += 1
    if user.failed_logins >= MAX_FAILED_LOGINS:
        user.failed_logins, user.locked_until = 0, now + LOCKOUT
    session.commit()
    raise invalid


# ---------------------------------------------------------------- loans


def calculate(product_code: str, amount: int, tenure_months: int) -> dict[str, int]:
    """EMI quote in paise. Totals come from the real schedule, so they match what the customer will pay."""
    problems = rules.validate_terms(product_code, amount, tenure_months)
    if problems:
        raise Invalid("Please correct the highlighted fields", fields=problems)
    product = rules.PRODUCTS[product_code]
    principal = amount * 100
    schedule = rules.build_schedule(principal, product.rate_bps, tenure_months, date(2000, 1, 1))
    total = sum(row.payment_paise for row in schedule)
    return {
        "rate_bps": product.rate_bps,
        "emi": rules.emi_paise(principal, product.rate_bps, tenure_months),
        "total_payable": total,
        "total_interest": total - principal,
    }


def get_loan(session: Session, user: User, loan_id: int, *, for_change: bool = False) -> Loan:
    """Customers only see their own loans; staff see everything except private drafts."""
    # populate_existing: always take the row from this transaction, never a stale copy from the identity map.
    query = select(Loan).where(Loan.id == loan_id).execution_options(populate_existing=True)
    if for_change:
        query = query.with_for_update()
    loan = session.scalar(query)
    not_found = NotFound("Loan application not found")
    if loan is None:
        raise not_found
    if user.role == "CUSTOMER":
        if loan.customer_id != user.id and (for_change or not bugs.active("idor_loan_read")):
            raise not_found
    elif loan.status == "DRAFT":
        raise not_found
    return loan


def _validate_application(data: LoanIn) -> None:
    problems = rules.validate_terms(data.product, data.amount, data.tenure_months)
    pan_problem = rules.pan_error(data.pan)
    if pan_problem:
        problems["pan"] = pan_problem
    if problems:
        raise Invalid("Please correct the highlighted fields", fields=problems)


def _apply_terms(loan: Loan, data: LoanIn) -> None:
    product = rules.PRODUCTS[data.product]
    loan.product = data.product
    loan.amount_paise = data.amount * 100
    loan.tenure_months = data.tenure_months
    loan.annual_rate_bps = product.rate_bps
    loan.emi_paise = rules.emi_paise(loan.amount_paise, product.rate_bps, data.tenure_months)
    loan.monthly_income_paise = data.monthly_income * 100
    loan.employment_type = data.employment_type
    loan.pan = data.pan


def _audit(
    session: Session,
    loan: Loan,
    actor: User | None,
    action: str,
    from_status: str | None,
    to_status: str | None,
    remarks: str | None = None,
) -> None:
    session.add(
        AuditEvent(
            loan_id=loan.id,
            actor_id=actor.id if actor else None,
            action=action,
            from_status=from_status,
            to_status=to_status,
            remarks=remarks,
            created_at=utcnow(),
        )
    )


def _notify(session: Session, loan: Loan, message: str) -> None:
    session.add(Notification(user_id=loan.customer_id, loan_id=loan.id, message=message, created_at=utcnow()))


def create_loan(session: Session, user: User, data: LoanIn) -> Loan:
    if user.role != "CUSTOMER":
        raise Forbidden("Only customers can apply for a loan")
    _validate_application(data)
    now = utcnow()
    loan = Loan(customer_id=user.id, status="DRAFT", created_at=now, updated_at=now)
    _apply_terms(loan, data)
    session.add(loan)
    session.flush()
    loan.reference = f"LP-{now.year}-{loan.id:06d}"
    _audit(session, loan, user, "CREATED", None, "DRAFT")
    session.commit()
    return loan


def update_loan(session: Session, user: User, loan_id: int, data: LoanIn) -> Loan:
    loan = get_loan(session, user, loan_id, for_change=True)
    if user.role != "CUSTOMER":
        raise Forbidden("Only the applicant can change an application")
    if loan.status != "DRAFT":
        raise Conflict("Only a draft application can be changed", code="NOT_EDITABLE")
    _validate_application(data)
    _apply_terms(loan, data)
    loan.updated_at = utcnow()
    _audit(session, loan, user, "UPDATED", "DRAFT", "DRAFT")
    session.commit()
    return loan


def list_loans(
    session: Session,
    user: User,
    *,
    status: str | None = None,
    product: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Loan], int]:
    query = select(Loan)
    if user.role == "CUSTOMER":
        query = query.where(Loan.customer_id == user.id)
    else:
        query = query.where(Loan.status != "DRAFT")
    if status:
        query = query.where(Loan.status == status)
    if product:
        query = query.where(Loan.product == product)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(query.order_by(Loan.id.desc()).offset((page - 1) * page_size).limit(page_size))
    return list(items), total


def review_queue(session: Session, user: User, search: str = "") -> list[Loan]:
    """Officers see loans to review, managers see loans to approve. Oldest first (first in, first out)."""
    status = QUEUE_STATUS.get(user.role)
    if status is None:
        raise Forbidden("Only loan officers and managers have a review queue")
    query = select(Loan).where(Loan.status == status).order_by(Loan.submitted_at, Loan.id)
    search = search.strip().upper()
    if search:
        query = query.where(Loan.reference.contains(search, autoescape=True))
    return list(session.scalars(query))


# ---------------------------------------------------------------- documents


def sniff_content_type(content: bytes) -> str | None:
    """Trust the file's magic bytes, not its name or the Content-Type the browser sent."""
    for signature, content_type in _SIGNATURES:
        if content.startswith(signature):
            return content_type
    return None


def clean_filename(name: str | None) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = "".join(char for char in base if char.isprintable()).strip()
    return base[:100] or "document"


def add_document(
    session: Session, user: User, loan_id: int, doc_type: str, filename: str | None, content: bytes
) -> Document:
    loan = get_loan(session, user, loan_id, for_change=True)
    if user.role != "CUSTOMER":
        raise Forbidden("Only the applicant can upload documents")
    if loan.status != "DRAFT":
        raise Conflict("Documents can only be added to a draft application", code="NOT_EDITABLE")
    if doc_type not in DOC_TYPES:
        raise Invalid("Choose a document type", fields={"doc_type": f"Choose one of: {', '.join(DOC_TYPES)}"})
    if not content:
        raise Invalid("The file is empty", fields={"file": "The file is empty"})
    if len(content) > MAX_UPLOAD_BYTES:
        raise TooLarge("Files must be 2 MB or smaller")
    content_type = sniff_content_type(content)
    if content_type is None:
        raise UnsupportedMedia("Only PDF, PNG and JPEG files are accepted")
    document = Document(
        loan_id=loan.id,
        doc_type=doc_type,
        filename=clean_filename(filename),
        content_type=content_type,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
        uploaded_at=utcnow(),
    )
    session.add(document)
    _audit(session, loan, user, "DOCUMENT_UPLOADED", "DRAFT", "DRAFT", f"{doc_type}: {document.filename}")
    session.commit()
    return document


def get_document(session: Session, user: User, loan_id: int, document_id: int) -> Document:
    loan = get_loan(session, user, loan_id)
    document = session.scalar(
        select(Document)
        .where(Document.id == document_id, Document.loan_id == loan.id)
        .options(undefer(Document.content))
    )
    if document is None:
        raise NotFound("Document not found")
    return document


# ---------------------------------------------------------------- workflow


def next_status(action: str, status: str, role: str) -> str:
    """403 if the role may never do this action; 409 if it may, but not in the loan's current status."""
    if not any(a == action and r == role for a, _, r in _TRANSITIONS):
        raise Forbidden(f"A {role.lower()} cannot {action} an application")
    new_status = _TRANSITIONS.get((action, status, role))
    if new_status is None:
        readable = status.replace("_", " ").lower()
        raise Conflict(f"Cannot {action} an application that is {readable}", code="INVALID_TRANSITION")
    return new_status


def allowed_actions(loan: Loan, user: User) -> list[str]:
    if user.role == "CUSTOMER" and loan.customer_id != user.id:
        return []
    return [action for action in ACTIONS if (action, loan.status, user.role) in _TRANSITIONS]


def submit_loan(session: Session, user: User, loan_id: int, today: date) -> Loan:
    loan = get_loan(session, user, loan_id, for_change=True)
    new_status = next_status("submit", loan.status, user.role)
    has_pan_card = any(document.doc_type == "PAN_CARD" for document in loan.documents)
    if not has_pan_card and not bugs.active("submit_without_pan"):
        raise Invalid(
            "Upload your PAN card before submitting",
            code="MISSING_DOCUMENT",
            fields={"documents": "A PAN card is required"},
        )
    birth_date = loan.customer.date_of_birth
    reasons = rules.eligibility_reasons(
        age=rules.age_on(birth_date, today) if birth_date else -1,
        employment_type=loan.employment_type,
        monthly_income_paise=loan.monthly_income_paise,
        emi=loan.emi_paise,
    )
    if reasons:
        raise Invalid("This application does not meet the eligibility rules", code="NOT_ELIGIBLE", reasons=reasons)
    now = utcnow()
    loan.status, loan.submitted_at, loan.updated_at = new_status, now, now
    _audit(session, loan, user, "SUBMITTED", "DRAFT", new_status)
    session.commit()
    return loan


def run_credit_check(loan_id: int, reference: str) -> str | None:
    """Background step after submit: ask the bureau for a score, then route or auto-reject the loan."""
    with session_scope() as session:
        loan = session.scalar(select(Loan).where(Loan.id == loan_id).with_for_update())
        if loan is None or loan.reference != reference or loan.status != "SUBMITTED":
            return None  # cancelled (or gone) while waiting
        report = bureau.get_credit_report(loan.pan)
        now = utcnow()
        loan.credit_score, loan.credit_band, loan.updated_at = report.score, report.band, now
        if report.score < rules.MIN_CREDIT_SCORE:
            loan.status, loan.decision_reasons, loan.decided_at = "REJECTED", "LOW_CREDIT_SCORE", now
            message = (
                f"Your application {loan.reference} was not approved: "
                f"the credit score is below {rules.MIN_CREDIT_SCORE}."
            )
        else:
            loan.status = "UNDER_REVIEW"
            message = f"Your application {loan.reference} passed the credit check and is now under review."
        _audit(
            session,
            loan,
            None,
            "CREDIT_CHECKED",
            "SUBMITTED",
            loan.status,
            f"Score {report.score} ({report.band}), bureau report {report.report_id}",
        )
        _notify(session, loan, message)
        return loan.status


def act_on_loan(session: Session, user: User, loan_id: int, action: str, remarks: str | None) -> Loan:
    """cancel / recommend / reject / approve."""
    if action not in _AUDIT_ACTION:
        raise NotFound(f"Unknown action: {action}")
    loan = get_loan(session, user, loan_id, for_change=True)
    new_status = next_status(action, loan.status, user.role)
    remarks = (remarks or "").strip() or None
    if action == "reject" and (remarks is None or len(remarks) < 5):
        raise Invalid("Give a reason for the rejection", fields={"remarks": "Enter at least 5 characters"})

    old_status, now = loan.status, utcnow()
    loan.status, loan.updated_at = new_status, now
    if action == "recommend":
        loan.recommended_by_id = user.id
    if action in ("approve", "reject"):
        loan.decided_by_id, loan.decided_at, loan.decision_remarks = user.id, now, remarks
    if action == "reject":
        loan.decision_reasons = "MANUAL_REVIEW"
    if action == "approve":
        for row in rules.build_schedule(loan.amount_paise, loan.annual_rate_bps, loan.tenure_months, now.date()):
            session.add(
                Installment(
                    loan_id=loan.id,
                    number=row.number,
                    due_date=row.due_date,
                    payment_paise=row.payment_paise,
                    principal_paise=row.principal_paise,
                    interest_paise=row.interest_paise,
                    balance_paise=row.balance_paise,
                )
            )
    if not (action == "reject" and bugs.active("reject_not_audited")):
        _audit(session, loan, user, _AUDIT_ACTION[action], old_status, new_status, remarks)
    if action in _CUSTOMER_MESSAGES:
        _notify(session, loan, _CUSTOMER_MESSAGES[action].format(ref=loan.reference))
    session.commit()
    return loan


def get_schedule(session: Session, user: User, loan_id: int) -> tuple[Loan, list[Installment]]:
    loan = get_loan(session, user, loan_id)
    if loan.status != "APPROVED":
        raise NotFound("The repayment schedule is available once the loan is approved", code="NO_SCHEDULE")
    return loan, list(loan.installments)


def get_history(session: Session, user: User, loan_id: int) -> list[AuditEvent]:
    loan = get_loan(session, user, loan_id)
    return list(session.scalars(select(AuditEvent).where(AuditEvent.loan_id == loan.id).order_by(AuditEvent.id)))


# ---------------------------------------------------------------- notifications


def notifications_for(session: Session, user: User, limit: int = 50) -> tuple[list[Notification], int]:
    items = session.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(limit)
    )
    return list(items), unread_count(session, user)


def unread_count(session: Session, user: User) -> int:
    return (
        session.scalar(select(func.count()).where(Notification.user_id == user.id, Notification.is_read.is_(False)))
        or 0
    )


def mark_notifications_read(session: Session, user: User) -> None:
    session.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True)
        .execution_options(synchronize_session=False)
    )
    session.commit()


# ---------------------------------------------------------------- reporting


def _percent(part: int, whole: int) -> Decimal:
    if not whole:
        return Decimal("0.00")
    return (Decimal(part * 100) / whole).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def dashboard(session: Session, product: str | None = None) -> dict:
    """Manager KPIs over every application that was ever submitted."""
    query = (
        select(Loan.product, Loan.status, func.count(), func.sum(Loan.amount_paise))
        .where(Loan.submitted_at.is_not(None))
        .group_by(Loan.product, Loan.status)
    )
    if product:
        query = query.where(Loan.product == product)
    per_product = {
        code: {"product": code, "applications": 0, "approved": 0, "rejected": 0, "approved_amount_paise": 0}
        for code in rules.PRODUCTS
        if product in (None, code)
    }
    by_status: dict[str, int] = {}
    for code, status, count, amount in session.execute(query):
        entry = per_product[code]
        entry["applications"] += count
        if status == "APPROVED":
            entry["approved"] += count
        if status == "REJECTED":
            entry["rejected"] += count
        if status == "APPROVED" or (status == "REJECTED" and bugs.active("kpi_counts_rejected")):
            entry["approved_amount_paise"] += int(amount or 0)
        by_status[status] = by_status.get(status, 0) + count

    approved = by_status.get("APPROVED", 0)
    rejected = by_status.get("REJECTED", 0)
    approved_amount = sum(entry["approved_amount_paise"] for entry in per_product.values())
    average = (Decimal(approved_amount) / approved).quantize(Decimal(1), ROUND_HALF_UP) if approved else Decimal(0)
    return {
        "product": product,
        "applications": sum(by_status.values()),
        "approved": approved,
        "rejected": rejected,
        "pending_approval": by_status.get("PENDING_APPROVAL", 0),
        "under_review": by_status.get("UNDER_REVIEW", 0),
        "approval_rate": _percent(approved, approved + rejected),
        "approved_amount_paise": approved_amount,
        "average_approved_amount_paise": int(average),
        "by_product": list(per_product.values()),
    }


CSV_COLUMNS = [
    "reference",
    "product",
    "applicant",
    "amount",
    "tenure_months",
    "annual_rate",
    "emi",
    "status",
    "credit_score",
    "submitted_at",
    "decided_at",
]


def _money(paise: int) -> str:
    return f"{paise // 100}.{paise % 100:02d}"


def loans_csv(session: Session, product: str | None = None, status: str | None = None) -> str:
    query = (
        select(Loan, User.full_name)
        .join(User, Loan.customer_id == User.id)
        .where(Loan.submitted_at.is_not(None))
        .order_by(Loan.id)
    )
    if product:
        query = query.where(Loan.product == product)
    if status:
        query = query.where(Loan.status == status)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for loan, applicant in session.execute(query):
        writer.writerow(
            [
                loan.reference,
                loan.product,
                applicant,
                _money(loan.amount_paise),
                loan.tenure_months,
                f"{loan.annual_rate_bps / 100:.2f}",
                _money(loan.emi_paise),
                loan.status,
                loan.credit_score or "",
                loan.submitted_at.isoformat(timespec="seconds") if loan.submitted_at else "",
                loan.decided_at.isoformat(timespec="seconds") if loan.decided_at else "",
            ]
        )
    return buffer.getvalue()
