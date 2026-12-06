"""Server-rendered pages (Jinja2 + Bootstrap CSS). They call the same services as the JSON API."""

from __future__ import annotations

import base64
import json
import math
from pathlib import Path as FilePath
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Path, Query, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from . import __version__, bugs, rules, services
from .config import settings
from .db import SessionLocal, get_session
from .errors import AppError, Forbidden, NotFound
from .models import User, utcnow
from .schemas import LoanIn, RegisterIn, field_messages
from .security import COOKIE_NAME, create_token, optional_user, user_id_from_token

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(FilePath(__file__).parent / "templates"))

FLASH_COOKIE = "lp_flash"
SCHEDULE_PAGE_SIZE = 12
Db = Annotated[Session, Depends(get_session)]
MaybeUser = Annotated[User | None, Depends(optional_user)]
LoanId = Annotated[int, Path(ge=1, le=2_147_483_647)]

STATUS_LABELS = {
    "DRAFT": "Draft",
    "SUBMITTED": "Submitted",
    "UNDER_REVIEW": "Under review",
    "PENDING_APPROVAL": "Pending approval",
    "APPROVED": "Approved",
    "REJECTED": "Rejected",
    "CANCELLED": "Cancelled",
}
ROLE_LABELS = {"CUSTOMER": "Customer", "OFFICER": "Loan officer", "MANAGER": "Branch manager", "SYSTEM": "System"}
DOC_LABELS = {"PAN_CARD": "PAN card", "INCOME_PROOF": "Income proof", "ADDRESS_PROOF": "Address proof"}
EMPLOYMENT_LABELS = {"SALARIED": "Salaried", "SELF_EMPLOYED": "Self-employed"}
EVENT_LABELS = {
    "CREATED": "Draft created",
    "UPDATED": "Draft updated",
    "DOCUMENT_UPLOADED": "Document uploaded",
    "SUBMITTED": "Application submitted",
    "CREDIT_CHECKED": "Credit check completed",
    "RECOMMENDED": "Recommended for approval",
    "REJECTED": "Rejected",
    "APPROVED": "Approved",
    "CANCELLED": "Cancelled by the applicant",
}
REASON_LABELS = {
    "AGE_OUT_OF_RANGE": "the applicant must be 21 to 60 years old",
    "INCOME_BELOW_MINIMUM": "the monthly income is below the minimum for this employment type",
    "EMI_ABOVE_HALF_OF_INCOME": "the EMI would be more than half of the monthly income",
    "LOW_CREDIT_SCORE": "the credit score is below 650",
    "MANUAL_REVIEW": "declined after review",
}
DONE_MESSAGES = {
    "cancel": "Application {ref} was cancelled.",
    "recommend": "{ref} was recommended for approval.",
    "reject": "{ref} was rejected.",
    "approve": "{ref} was approved and its repayment schedule was created.",
}
ERROR_TITLES = {
    403: "Access denied",
    404: "Page not found",
    405: "Not allowed",
    409: "Not possible right now",
    413: "File too large",
    415: "Unsupported file",
    422: "Check your input",
    500: "Something went wrong",
}

templates.env.filters["inr"] = rules.format_inr
templates.env.filters["date"] = lambda value: value.strftime("%d %b %Y") if value else ""
templates.env.filters["datetime"] = lambda value: value.strftime("%d %b %Y, %H:%M UTC") if value else ""
templates.env.filters["filesize"] = lambda size: f"{size} bytes" if size < 1024 else f"{size / 1024:.1f} KB"
templates.env.globals.update(
    plural=lambda count, noun: f"{count} {noun}{'' if count == 1 else 's'}",
    status_label=lambda status: STATUS_LABELS.get(status, status),
    role_label=lambda role: ROLE_LABELS.get(role, role),
    doc_label=lambda doc_type: DOC_LABELS.get(doc_type, doc_type),
    event_label=lambda action: EVENT_LABELS.get(action, action),
    reason_label=lambda reason: REASON_LABELS.get(reason, reason),
    products=rules.PRODUCTS,
    version=__version__,
    unsafe_remarks=bugs.active("remarks_unescaped"),
)
PRODUCT_OPTIONS = [(code, f"{p.name} ({p.rate_bps / 100:.2f}% p.a.)") for code, p in rules.PRODUCTS.items()]
EMPLOYMENT_OPTIONS = list(EMPLOYMENT_LABELS.items())
DOC_OPTIONS = list(DOC_LABELS.items())


class LoginRequired(Exception):
    """Raised when a page needs a signed-in user; answered with a redirect to /login."""


def page_user(user: MaybeUser) -> User:
    if user is None:
        raise LoginRequired
    return user


PageUser = Annotated[User, Depends(page_user)]


# ---------------------------------------------------------------- helpers


def _home_for(user: User) -> str:
    return "/loans" if user.role == "CUSTOMER" else "/queue"


def _safe_next(value: str, default: str) -> str:
    """Only allow local paths, so /login?next=//evil.example can't send users to another site."""
    if value.startswith("/") and not value.startswith(("//", "/\\")) and value.isprintable():
        return value
    return default


def _set_flash(response: Response, message: str, level: str = "success") -> None:
    payload = json.dumps({"m": message, "l": level}).encode()
    response.set_cookie(
        FLASH_COOKIE, base64.urlsafe_b64encode(payload).decode(), max_age=60, httponly=True, samesite="lax", path="/"
    )


def _read_flash(request: Request) -> dict | None:
    raw = request.cookies.get(FLASH_COOKIE)
    if not raw:
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(raw.encode()))
        level = data["l"] if data["l"] in ("success", "info", "warning", "danger") else "info"
        return {"message": str(data["m"])[:300], "level": level}
    except (ValueError, KeyError, TypeError):
        return None


def _redirect(url: str, message: str | None = None, level: str = "success") -> RedirectResponse:
    response = RedirectResponse(url, status_code=303)
    if message:
        _set_flash(response, message, level)
    return response


def _set_session(response: Response, request: Request, user: User) -> None:
    response.set_cookie(
        COOKIE_NAME,
        create_token(user),
        max_age=settings.token_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )


def render(
    request: Request, name: str, session: Session | None, user: User | None, *, status_code: int = 200, **context
) -> Response:
    flash = _read_flash(request)
    unread = services.unread_count(session, user) if session is not None and user is not None else 0
    context.update(user=user, flash=flash, unread=unread)
    context.setdefault("errors", {})
    context.setdefault("active", "")
    response = templates.TemplateResponse(request, name, context, status_code=status_code)
    if flash:
        response.delete_cookie(FLASH_COOKIE, path="/")
    return response


def login_redirect(request: Request) -> RedirectResponse:
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    url = f"/login?next={quote(target)}" if request.method == "GET" else "/login"
    return _redirect(url, "Please sign in to continue.", "info")


def error_page(request: Request, status_code: int, message: str) -> Response:
    """Rendered by the app-wide exception handlers for page (non-API) requests."""
    title = ERROR_TITLES.get(status_code, "Something went wrong")
    token = request.cookies.get(COOKIE_NAME)
    user_id = user_id_from_token(token) if token else None
    try:
        with SessionLocal() as session:
            user = session.get(User, user_id) if user_id else None
            return render(
                request,
                "error.html",
                session,
                user,
                status_code=status_code,
                title=title,
                message=message,
                status_code_value=status_code,
            )
    except Exception:  # the database itself may be the problem; still show a page
        return render(
            request,
            "error.html",
            None,
            None,
            status_code=status_code,
            title=title,
            message=message,
            status_code_value=status_code,
        )


def _app_error_text(exc: AppError) -> str:
    if exc.reasons:
        return f"{exc.message}: {'; '.join(REASON_LABELS.get(r, r) for r in exc.reasons)}."
    if exc.fields:
        return f"{exc.message}: {'; '.join(exc.fields.values())}."
    return exc.message


# ---------------------------------------------------------------- sign in / out


@router.get("/")
def home(user: MaybeUser) -> RedirectResponse:
    return RedirectResponse(_home_for(user) if user else "/login", status_code=303)


@router.get("/login")
def login_page(
    request: Request, session: Db, user: MaybeUser, next_url: Annotated[str, Query(alias="next", max_length=500)] = ""
) -> Response:
    if user:
        return RedirectResponse(_home_for(user), status_code=303)
    return render(request, "login.html", session, None, next=_safe_next(next_url, ""), email="")


@router.post("/login")
def login_submit(
    request: Request,
    session: Db,
    email: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    next_url: Annotated[str, Form(alias="next")] = "",
) -> Response:
    try:
        user = services.login(session, email[:254], password[:64])
    except AppError as exc:
        return render(
            request,
            "login.html",
            session,
            None,
            status_code=exc.status,
            error=exc.message,
            email=email[:254],
            next=_safe_next(next_url, ""),
        )
    response = _redirect(_safe_next(next_url, _home_for(user)))
    _set_session(response, request, user)
    return response


@router.post("/logout")
def logout() -> RedirectResponse:
    response = _redirect("/login", "You have signed out.", "info")
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


@router.get("/register")
def register_page(request: Request, session: Db, user: MaybeUser) -> Response:
    if user:
        return RedirectResponse(_home_for(user), status_code=303)
    return render(request, "register.html", session, None, form={})


@router.post("/register")
def register_submit(
    request: Request,
    session: Db,
    full_name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    confirm_password: Annotated[str, Form()] = "",
    date_of_birth: Annotated[str, Form()] = "",
    phone: Annotated[str, Form()] = "",
) -> Response:
    form = {"full_name": full_name, "email": email, "date_of_birth": date_of_birth, "phone": phone}
    errors: dict[str, str] = {}
    data = None
    try:
        data = RegisterIn(
            full_name=full_name,
            email=email,
            password=password,
            phone=phone or None,
            date_of_birth=date_of_birth or None,
        )
    except ValidationError as exc:
        errors = field_messages(exc.errors())
    if password != confirm_password:
        errors.setdefault("confirm_password", "The passwords do not match")
    if data is not None and not errors:
        try:
            user = services.register(session, data)
        except AppError as exc:
            errors = dict(exc.fields) or {"email": exc.message}
        else:
            response = _redirect("/loans", f"Welcome, {user.full_name}! Your account is ready.")
            _set_session(response, request, user)
            return response
    return render(request, "register.html", session, None, status_code=422, form=form, errors=errors)


# ---------------------------------------------------------------- calculator


@router.get("/emi-calculator")
def emi_page(
    request: Request, session: Db, user: MaybeUser, product: str = "PERSONAL", amount: str = "", tenure_months: str = ""
) -> Response:
    form = {"product": product, "amount": amount, "tenure_months": tenure_months}
    errors: dict[str, str] = {}
    result = None
    if amount or tenure_months:
        numbers = {}
        for field, raw in (("amount", amount), ("tenure_months", tenure_months)):
            try:
                numbers[field] = int(raw)
            except ValueError:
                errors[field] = "Enter a whole number"
        if not errors:
            try:
                quote_ = services.calculate(product, numbers["amount"], numbers["tenure_months"])
                result = {**quote_, "rate": f"{quote_['rate_bps'] / 100:.2f}"}
            except AppError as exc:
                errors = dict(exc.fields)
    return render(
        request,
        "emi.html",
        session,
        user,
        status_code=422 if errors else 200,
        form=form,
        errors=errors,
        result=result,
        product_options=PRODUCT_OPTIONS,
        active="emi",
    )


# ---------------------------------------------------------------- customer pages


@router.get("/loans")
def loans_page(request: Request, session: Db, user: PageUser) -> Response:
    if user.role != "CUSTOMER":
        return RedirectResponse("/queue", status_code=303)
    loans, _ = services.list_loans(session, user, page_size=100)
    return render(request, "loans.html", session, user, loans=loans, active="loans")


def _apply_context(form: dict, errors: dict) -> dict:
    return {
        "form": form,
        "errors": errors,
        "product_options": PRODUCT_OPTIONS,
        "employment_options": EMPLOYMENT_OPTIONS,
        "income_label_missing": bugs.active("income_label_missing"),
        "min_income": rules.MIN_MONTHLY_INCOME,
        "active": "apply",
    }


@router.get("/loans/new")
def apply_page(request: Request, session: Db, user: PageUser) -> Response:
    if user.role != "CUSTOMER":
        raise Forbidden("Only customers can apply for a loan")
    form = {"product": "PERSONAL", "employment_type": "SALARIED"}
    return render(request, "apply.html", session, user, **_apply_context(form, {}))


@router.post("/loans/new")
def apply_submit(
    request: Request,
    session: Db,
    user: PageUser,
    product: Annotated[str, Form()] = "",
    amount: Annotated[str, Form()] = "",
    tenure_months: Annotated[str, Form()] = "",
    monthly_income: Annotated[str, Form()] = "",
    employment_type: Annotated[str, Form()] = "",
    pan: Annotated[str, Form()] = "",
) -> Response:
    form = {
        "product": product,
        "amount": amount,
        "tenure_months": tenure_months,
        "monthly_income": monthly_income,
        "employment_type": employment_type,
        "pan": pan,
    }
    try:
        data = LoanIn(**form)
        loan = services.create_loan(session, user, data)
    except ValidationError as exc:
        errors = field_messages(exc.errors())
    except AppError as exc:
        if exc.status == 403:
            raise
        errors = dict(exc.fields) or {"form": exc.message}
    else:
        return _redirect(f"/loans/{loan.id}", f"Draft {loan.reference} saved. Upload your PAN card, then submit.")
    return render(request, "apply.html", session, user, status_code=422, **_apply_context(form, errors))


@router.get("/loans/{loan_id}")
def loan_page(request: Request, loan_id: LoanId, session: Db, user: PageUser, page: str = "1") -> Response:
    loan = services.get_loan(session, user, loan_id)
    installments = list(loan.installments) if loan.status == "APPROVED" else []
    pages = max(1, math.ceil(len(installments) / SCHEDULE_PAGE_SIZE))
    try:
        current = min(max(int(page), 1), pages)
    except ValueError:
        current = 1
    start = (current - 1) * SCHEDULE_PAGE_SIZE
    rows = installments[start : start + SCHEDULE_PAGE_SIZE]
    is_owner = user.role == "CUSTOMER" and loan.customer_id == user.id
    polls = is_owner and loan.status in ("SUBMITTED", "UNDER_REVIEW", "PENDING_APPROVAL")
    return render(
        request,
        "loan.html",
        session,
        user,
        loan=loan,
        history=services.get_history(session, user, loan_id),
        actions=services.allowed_actions(loan, user),
        is_owner=is_owner,
        poll_url=f"/api/loans/{loan.id}/status" if polls and not bugs.active("status_poll_stops") else None,
        rows=rows,
        total_rows=len(installments),
        total_payment=sum(row.payment_paise for row in installments),
        page=current,
        pages=pages,
        first_row=start + 1,
        last_row=start + len(rows),
        doc_options=DOC_OPTIONS,
        employment_label=EMPLOYMENT_LABELS.get(loan.employment_type, loan.employment_type),
        active="loans" if is_owner else "queue",
    )


@router.post("/loans/{loan_id}/documents")
def upload_document(
    loan_id: LoanId,
    session: Db,
    user: PageUser,
    doc_type: Annotated[str, Form()] = "",
    file: Annotated[UploadFile | None, File()] = None,
) -> RedirectResponse:
    content = file.file.read(services.MAX_UPLOAD_BYTES + 1) if file else b""
    try:
        document = services.add_document(session, user, loan_id, doc_type, file.filename if file else None, content)
    except AppError as exc:
        if exc.status in (403, 404):
            raise
        return _redirect(f"/loans/{loan_id}", _app_error_text(exc), "danger")
    return _redirect(f"/loans/{loan_id}", f"{DOC_LABELS[document.doc_type]} uploaded: {document.filename}")


@router.post("/loans/{loan_id}/actions/{action}")
def loan_action(
    request: Request,
    loan_id: LoanId,
    action: str,
    session: Db,
    user: PageUser,
    remarks: Annotated[str, Form(max_length=500)] = "",
) -> RedirectResponse:
    if action not in services.ACTIONS:
        raise NotFound("Unknown action")
    try:
        if action == "submit":
            loan = services.submit_loan(session, user, loan_id, utcnow().date())
            request.app.state.credit_checks.schedule(loan.id, loan.reference)
            message = f"Application {loan.reference} submitted. The credit check is running now."
        else:
            loan = services.act_on_loan(session, user, loan_id, action, remarks)
            message = DONE_MESSAGES[action].format(ref=loan.reference)
    except AppError as exc:
        if exc.status in (403, 404):
            raise
        return _redirect(f"/loans/{loan_id}", _app_error_text(exc), "danger")
    return _redirect("/queue" if user.role in services.STAFF_ROLES else f"/loans/{loan_id}", message)


@router.get("/notifications")
def notifications_page(request: Request, session: Db, user: PageUser) -> Response:
    items, _ = services.notifications_for(session, user)
    unread_ids = {item.id for item in items if not item.is_read}
    services.mark_notifications_read(session, user)
    return render(
        request, "notifications.html", session, user, items=items, unread_ids=unread_ids, active="notifications"
    )


# ---------------------------------------------------------------- staff pages


@router.get("/queue")
def queue_page(request: Request, session: Db, user: PageUser, q: Annotated[str, Query(max_length=30)] = "") -> Response:
    if user.role not in services.STAFF_ROLES:
        return RedirectResponse("/loans", status_code=303)
    heading = "Applications to review" if user.role == "OFFICER" else "Applications awaiting your approval"
    return render(
        request,
        "queue.html",
        session,
        user,
        loans=services.review_queue(session, user, q),
        q=q,
        heading=heading,
        active="queue",
    )


@router.get("/dashboard")
def dashboard_page(request: Request, session: Db, user: PageUser, product: str = "") -> Response:
    if user.role != "MANAGER":
        raise Forbidden("Only branch managers can see the dashboard")
    selected = product if product in rules.PRODUCTS else None
    kpis = services.dashboard(session, selected)
    most = max([entry["applications"] for entry in kpis["by_product"]] + [1])
    csv_url = "/api/reports/loans.csv" + (f"?product={selected}" if selected else "")
    return render(
        request,
        "dashboard.html",
        session,
        user,
        kpis=kpis,
        selected=selected or "",
        most=most,
        csv_url=csv_url,
        product_options=PRODUCT_OPTIONS,
        active="dashboard",
    )
