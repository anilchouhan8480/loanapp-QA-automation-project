"""JSON API (documented at /docs). Every error uses the same shape: {"error": {"code", "message", ...}}."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Path, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from . import __version__, bugs, rules, services
from .config import settings
from .db import get_session
from .models import AuditEvent, Document, Installment, Loan, Notification, User, utcnow
from .schemas import (
    ActionIn,
    AuditEventOut,
    DashboardOut,
    DocType,
    DocumentOut,
    EmiOut,
    ErrorOut,
    HealthOut,
    InstallmentOut,
    LoanIn,
    LoanOut,
    LoanPage,
    LoanStatus,
    LoginIn,
    NotificationOut,
    NotificationsOut,
    ProductCode,
    ProductKpi,
    ProductOut,
    RegisterIn,
    ScheduleOut,
    StatusOut,
    TokenOut,
    UserOut,
)
from .security import create_token, current_user, require_roles

router = APIRouter(prefix="/api")
health_router = APIRouter()

Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]
Manager = Annotated[User, Depends(require_roles("MANAGER"))]
LoanId = Annotated[int, Path(ge=1, le=2_147_483_647, description="Loan application id")]
DocumentId = Annotated[int, Path(ge=1, le=2_147_483_647, description="Document id")]

_ERROR_TEXT = {
    401: "Not signed in, or the token is invalid or expired",
    403: "Your role is not allowed to do this",
    404: "Not found (customers also get 404 for other customers' loans)",
    409: "Not allowed in the application's current status",
    413: "File is larger than 2 MB",
    415: "File is not a PDF, PNG or JPEG",
    422: "Validation or business-rule error",
    429: "Too many failed sign-in attempts",
}


def errors(*codes: int) -> dict:
    return {code: {"model": ErrorOut, "description": _ERROR_TEXT[code]} for code in codes}


def _rupees(paise: int) -> float:
    return paise / 100


def _utc(moment: datetime | None) -> datetime | None:
    return moment.replace(tzinfo=UTC) if moment else None


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        date_of_birth=user.date_of_birth,
        phone=user.phone,
    )


def document_out(document: Document) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        doc_type=document.doc_type,
        filename=document.filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        sha256=document.sha256,
        uploaded_at=_utc(document.uploaded_at),
    )


def loan_out(loan: Loan, user: User) -> LoanOut:
    return LoanOut(
        id=loan.id,
        reference=loan.reference,
        customer_id=loan.customer_id,
        customer_name=loan.customer.full_name,
        product=loan.product,
        amount=_rupees(loan.amount_paise),
        tenure_months=loan.tenure_months,
        annual_rate=loan.annual_rate_bps / 100,
        emi=_rupees(loan.emi_paise),
        monthly_income=_rupees(loan.monthly_income_paise),
        employment_type=loan.employment_type,
        pan=loan.pan,
        status=loan.status,
        credit_score=loan.credit_score,
        credit_band=loan.credit_band,
        decision_reasons=loan.decision_reasons.split(",") if loan.decision_reasons else [],
        decision_remarks=loan.decision_remarks,
        recommended_by=loan.recommended_by.full_name if loan.recommended_by else None,
        decided_by=loan.decided_by.full_name if loan.decided_by else None,
        created_at=_utc(loan.created_at),
        updated_at=_utc(loan.updated_at),
        submitted_at=_utc(loan.submitted_at),
        decided_at=_utc(loan.decided_at),
        documents=[document_out(document) for document in loan.documents],
        allowed_actions=services.allowed_actions(loan, user),
    )


def installment_out(row: Installment) -> InstallmentOut:
    return InstallmentOut(
        number=row.number,
        due_date=row.due_date,
        payment=_rupees(row.payment_paise),
        principal=_rupees(row.principal_paise),
        interest=_rupees(row.interest_paise),
        balance=_rupees(row.balance_paise),
    )


def audit_out(event: AuditEvent) -> AuditEventOut:
    return AuditEventOut(
        id=event.id,
        action=event.action,
        from_status=event.from_status,
        to_status=event.to_status,
        remarks=event.remarks,
        actor_name=event.actor.full_name if event.actor else "LoanPath system",
        actor_role=event.actor.role if event.actor else "SYSTEM",
        created_at=_utc(event.created_at),
    )


def notification_out(item: Notification) -> NotificationOut:
    return NotificationOut(
        id=item.id, message=item.message, loan_id=item.loan_id, is_read=item.is_read, created_at=_utc(item.created_at)
    )


# ---------------------------------------------------------------- auth


@router.post(
    "/auth/register",
    status_code=201,
    response_model=UserOut,
    tags=["auth"],
    responses=errors(409, 422),
    summary="Create a customer account",
)
def register(data: RegisterIn, session: Db) -> UserOut:
    return user_out(services.register(session, data))


@router.post(
    "/auth/login",
    response_model=TokenOut,
    tags=["auth"],
    responses=errors(401, 422, 429),
    summary="Sign in and get a bearer token",
)
def login(data: LoginIn, session: Db) -> TokenOut:
    user = services.login(session, data.email, data.password)
    return TokenOut(access_token=create_token(user), expires_in=settings.token_minutes * 60, user=user_out(user))


@router.get("/me", response_model=UserOut, tags=["auth"], responses=errors(401), summary="The signed-in user")
def me(user: CurrentUser) -> UserOut:
    return user_out(user)


# ---------------------------------------------------------------- products and calculator


@router.get("/products", response_model=list[ProductOut], tags=["calculator"], summary="Loan products and limits")
def products() -> list[ProductOut]:
    return [
        ProductOut(
            code=p.code,
            name=p.name,
            min_amount=p.min_amount,
            max_amount=p.max_amount,
            min_tenure_months=p.min_tenure,
            max_tenure_months=p.max_tenure,
            annual_rate=p.rate_bps / 100,
        )
        for p in rules.PRODUCTS.values()
    ]


@router.get("/emi", response_model=EmiOut, tags=["calculator"], responses=errors(422), summary="EMI quote")
def emi(
    product: Annotated[ProductCode, Query(openapi_examples={"personal": {"value": "PERSONAL"}})],
    amount: Annotated[
        int, Query(ge=1, le=100_000_000, description="Whole rupees", openapi_examples={"personal": {"value": 250000}})
    ],
    tenure_months: Annotated[int, Query(ge=1, le=600, openapi_examples={"personal": {"value": 24}})],
):
    quote_ = services.calculate(product, amount, tenure_months)
    body = EmiOut(
        product=product,
        amount=float(amount),
        tenure_months=tenure_months,
        annual_rate=quote_["rate_bps"] / 100,
        emi=_rupees(quote_["emi"]),
        total_interest=_rupees(quote_["total_interest"]),
        total_payable=_rupees(quote_["total_payable"]),
    )
    if bugs.active("emi_as_string"):
        data = body.model_dump()
        for key in ("amount", "emi", "total_interest", "total_payable"):
            data[key] = f"{data[key]:.2f}"
        return JSONResponse(data)
    return body


# ---------------------------------------------------------------- loans


@router.get(
    "/loans",
    response_model=LoanPage,
    tags=["loans"],
    responses=errors(401, 422),
    summary="List loans (customers: their own; staff: all submitted)",
)
def list_loans(
    user: CurrentUser,
    session: Db,
    status: LoanStatus | None = None,
    product: ProductCode | None = None,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> LoanPage:
    items, total = services.list_loans(session, user, status=status, product=product, page=page, page_size=page_size)
    return LoanPage(items=[loan_out(loan, user) for loan in items], total=total, page=page, page_size=page_size)


@router.post(
    "/loans",
    status_code=201,
    response_model=LoanOut,
    tags=["loans"],
    responses=errors(401, 403, 422),
    summary="Start a draft application",
)
def create_loan(data: LoanIn, user: CurrentUser, session: Db) -> LoanOut:
    return loan_out(services.create_loan(session, user, data), user)


@router.get("/loans/{loan_id}", response_model=LoanOut, tags=["loans"], responses=errors(401, 404, 422))
def get_loan(loan_id: LoanId, user: CurrentUser, session: Db) -> LoanOut:
    return loan_out(services.get_loan(session, user, loan_id), user)


@router.put(
    "/loans/{loan_id}",
    response_model=LoanOut,
    tags=["loans"],
    responses=errors(401, 403, 404, 409, 422),
    summary="Change a draft application",
)
def update_loan(loan_id: LoanId, data: LoanIn, user: CurrentUser, session: Db) -> LoanOut:
    return loan_out(services.update_loan(session, user, loan_id, data), user)


@router.get(
    "/loans/{loan_id}/status",
    response_model=StatusOut,
    tags=["loans"],
    responses=errors(401, 404, 422),
    summary="Lightweight status for polling",
)
def loan_status(loan_id: LoanId, user: CurrentUser, session: Db) -> StatusOut:
    loan = services.get_loan(session, user, loan_id)
    return StatusOut(id=loan.id, reference=loan.reference, status=loan.status, updated_at=_utc(loan.updated_at))


@router.post(
    "/loans/{loan_id}/documents",
    status_code=201,
    response_model=DocumentOut,
    tags=["documents"],
    responses=errors(401, 403, 404, 409, 413, 415, 422),
    summary="Upload a PDF, PNG or JPEG (max 2 MB)",
)
def upload_document(
    loan_id: LoanId,
    doc_type: Annotated[DocType, Form()],
    file: Annotated[UploadFile, File(description="PDF, PNG or JPEG, up to 2 MB")],
    user: CurrentUser,
    session: Db,
) -> DocumentOut:
    content = file.file.read(services.MAX_UPLOAD_BYTES + 1)
    return document_out(services.add_document(session, user, loan_id, doc_type, file.filename, content))


@router.get(
    "/loans/{loan_id}/documents/{document_id}",
    tags=["documents"],
    response_class=Response,
    responses={
        200: {
            "description": "The uploaded file",
            "content": {"application/pdf": {}, "image/png": {}, "image/jpeg": {}},
        },
        **errors(401, 404, 422),
    },
    summary="Download a document",
)
def download_document(loan_id: LoanId, document_id: DocumentId, user: CurrentUser, session: Db) -> Response:
    document = services.get_document(session, user, loan_id, document_id)
    fallback = document.filename.encode("ascii", "ignore").decode().replace('"', "").replace("\\", "") or "document"
    disposition = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(document.filename)}"
    return Response(document.content, media_type=document.content_type, headers={"Content-Disposition": disposition})


# ---------------------------------------------------------------- workflow


@router.post(
    "/loans/{loan_id}/submit",
    status_code=202,
    response_model=LoanOut,
    tags=["workflow"],
    responses=errors(401, 403, 404, 409, 422),
    summary="Submit a draft. The credit check then runs in the background (poll /status).",
)
def submit_loan(loan_id: LoanId, request: Request, user: CurrentUser, session: Db) -> LoanOut:
    loan = services.submit_loan(session, user, loan_id, utcnow().date())
    request.app.state.credit_checks.schedule(loan.id, loan.reference)
    return loan_out(loan, user)


def _action_endpoint(action: str):
    def endpoint(loan_id: LoanId, user: CurrentUser, session: Db, body: ActionIn | None = None) -> LoanOut:
        loan = services.act_on_loan(session, user, loan_id, action, body.remarks if body else None)
        return loan_out(loan, user)

    return endpoint


for _action, _summary in (
    ("cancel", "Customer withdraws an application"),
    ("recommend", "Loan officer recommends the application for approval"),
    ("reject", "Officer or manager rejects the application (remarks required)"),
    ("approve", "Manager gives final approval and the repayment schedule is created"),
):
    router.add_api_route(
        f"/loans/{{loan_id}}/{_action}",
        _action_endpoint(_action),
        methods=["POST"],
        response_model=LoanOut,
        tags=["workflow"],
        responses=errors(401, 403, 404, 409, 422),
        summary=_summary,
        name=f"{_action}_loan",
    )


@router.get(
    "/loans/{loan_id}/schedule",
    response_model=ScheduleOut,
    tags=["workflow"],
    responses=errors(401, 404, 422),
    summary="Repayment schedule of an approved loan",
)
def schedule(loan_id: LoanId, user: CurrentUser, session: Db) -> ScheduleOut:
    loan, rows = services.get_schedule(session, user, loan_id)
    total = sum(row.payment_paise for row in rows)
    return ScheduleOut(
        loan_id=loan.id,
        reference=loan.reference,
        emi=_rupees(loan.emi_paise),
        total_payment=_rupees(total),
        total_interest=_rupees(total - loan.amount_paise),
        installments=[installment_out(row) for row in rows],
    )


@router.get(
    "/loans/{loan_id}/history",
    response_model=list[AuditEventOut],
    tags=["workflow"],
    responses=errors(401, 404, 422),
    summary="Audit trail of an application",
)
def history(loan_id: LoanId, user: CurrentUser, session: Db) -> list[AuditEventOut]:
    return [audit_out(event) for event in services.get_history(session, user, loan_id)]


# ---------------------------------------------------------------- notifications


@router.get("/notifications", response_model=NotificationsOut, tags=["notifications"], responses=errors(401))
def notifications(user: CurrentUser, session: Db) -> NotificationsOut:
    items, unread = services.notifications_for(session, user)
    return NotificationsOut(unread=unread, items=[notification_out(item) for item in items])


@router.post(
    "/notifications/read",
    response_model=NotificationsOut,
    tags=["notifications"],
    responses=errors(401),
    summary="Mark all notifications as read",
)
def read_notifications(user: CurrentUser, session: Db) -> NotificationsOut:
    services.mark_notifications_read(session, user)
    items, unread = services.notifications_for(session, user)
    return NotificationsOut(unread=unread, items=[notification_out(item) for item in items])


# ---------------------------------------------------------------- reporting (managers)


@router.get(
    "/dashboard", response_model=DashboardOut, tags=["reports"], responses=errors(401, 403, 422), summary="Manager KPIs"
)
def dashboard(user: Manager, session: Db, product: ProductCode | None = None) -> DashboardOut:
    kpis = services.dashboard(session, product)
    return DashboardOut(
        product=kpis["product"],
        applications=kpis["applications"],
        approved=kpis["approved"],
        rejected=kpis["rejected"],
        pending_approval=kpis["pending_approval"],
        under_review=kpis["under_review"],
        approval_rate=float(kpis["approval_rate"]),
        approved_amount=_rupees(kpis["approved_amount_paise"]),
        average_approved_amount=_rupees(kpis["average_approved_amount_paise"]),
        by_product=[
            ProductKpi(
                product=entry["product"],
                applications=entry["applications"],
                approved=entry["approved"],
                rejected=entry["rejected"],
                approved_amount=_rupees(entry["approved_amount_paise"]),
            )
            for entry in kpis["by_product"]
        ],
    )


@router.get(
    "/reports/loans.csv",
    tags=["reports"],
    response_class=Response,
    responses={
        200: {"description": "CSV export", "content": {"text/csv": {"schema": {"type": "string"}}}},
        **errors(401, 403, 422),
    },
    summary="Export submitted applications as CSV",
)
def loans_csv(
    user: Manager, session: Db, product: ProductCode | None = None, status: LoanStatus | None = None
) -> Response:
    content = services.loans_csv(session, product, status)
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="loanpath-applications.csv"'},
    )


@health_router.get("/health", response_model=HealthOut, tags=["health"], summary="Liveness check")
def health() -> HealthOut:
    return HealthOut(status="ok", version=__version__, server_date=utcnow().date())
