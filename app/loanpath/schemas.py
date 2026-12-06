"""Request and response models. Together with the error shape they are the public API contract."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from .models import utcnow

ProductCode = Literal["PERSONAL", "VEHICLE", "EDUCATION"]
EmploymentType = Literal["SALARIED", "SELF_EMPLOYED"]
LoanStatus = Literal["DRAFT", "SUBMITTED", "UNDER_REVIEW", "PENDING_APPROVAL", "APPROVED", "REJECTED", "CANCELLED"]
Role = Literal["CUSTOMER", "OFFICER", "MANAGER"]
DocType = Literal["PAN_CARD", "INCOME_PROOF", "ADDRESS_PROOF"]

EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")
NAME_RE = re.compile(r"[A-Za-z][A-Za-z .'-]*")
PHONE_RE = re.compile(r"[6-9][0-9]{9}")


def is_clean(value: str) -> bool:
    """False for control characters and lone surrogates (they break databases, logs and CSV files)."""
    for char in value:
        code = ord(char)
        if (code < 32 and char not in "\t\n\r") or code == 127 or 0xD800 <= code <= 0xDFFF:
            return False
    return True


def _clean(value: str) -> str:
    if not is_clean(value):
        raise ValueError("Remove control characters from this field")
    return value


Text = Annotated[str, AfterValidator(_clean)]

_FRIENDLY = {
    "missing": "This field is required",
    "int_parsing": "Enter a whole number",
    "int_from_float": "Enter a whole number",
    "literal_error": "Choose one of the options",
    "date_parsing": "Enter a valid date",
    "date_type": "Enter a valid date",
    "date_from_datetime_parsing": "Enter a valid date",
    "json_invalid": "The request body is not valid JSON",
    "extra_forbidden": "This field is not allowed",
}


def field_messages(errors: list[dict], *, skip: int = 0) -> dict[str, str]:
    """Pydantic errors -> {field: readable message}. `skip` drops leading location parts such as "body"."""
    messages: dict[str, str] = {}
    for error in errors:
        location = [str(part) for part in error.get("loc", ())[skip:]]
        field = "body" if error.get("type") == "json_invalid" else ".".join(location) or "body"
        message = _FRIENDLY.get(error.get("type", "")) or str(error.get("msg", "Invalid value"))
        messages.setdefault(field, message.removeprefix("Value error, "))
    return messages


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterIn(_Input):
    email: Text = Field(max_length=254, examples=["asha.rao@example.com"])
    password: Text = Field(min_length=8, max_length=64, examples=["Secret@123"])
    full_name: Text = Field(min_length=2, max_length=100, examples=["Asha Rao"])
    date_of_birth: date = Field(examples=["1994-08-15"])
    phone: Text | None = Field(default=None, max_length=10, examples=["9876543210"])

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_RE.fullmatch(value):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        if not (re.search(r"[a-z]", value) and re.search(r"[A-Z]", value) and re.search(r"[0-9]", value)):
            raise ValueError("Use upper-case and lower-case letters and at least one digit")
        return value

    @field_validator("full_name")
    @classmethod
    def _full_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2 or not NAME_RE.fullmatch(value):
            raise ValueError("Use letters, spaces, dots, apostrophes or hyphens only")
        return value

    @field_validator("date_of_birth")
    @classmethod
    def _date_of_birth(cls, value: date) -> date:
        if not date(1900, 1, 1) <= value <= utcnow().date():
            raise ValueError("Enter a real date of birth")
        return value

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not PHONE_RE.fullmatch(value.strip()):
            raise ValueError("Enter a 10-digit Indian mobile number")
        return value.strip()


class LoginIn(_Input):
    email: Text = Field(max_length=254)
    password: Text = Field(max_length=64)


class LoanIn(_Input):
    # A valid example in the OpenAPI document: contract fuzzers start from it, so they also reach the
    # success path (random values almost never satisfy the product limits and PAN rules together).
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "product": "PERSONAL",
                    "amount": 250000,
                    "tenure_months": 24,
                    "monthly_income": 80000,
                    "employment_type": "SALARIED",
                    "pan": "ABCPE1234F",
                }
            ]
        },
    )

    product: ProductCode
    amount: int = Field(ge=1, le=100_000_000, description="Loan amount in whole rupees")
    tenure_months: int = Field(ge=1, le=600)
    monthly_income: int = Field(ge=0, le=100_000_000, description="Net monthly income in whole rupees")
    employment_type: EmploymentType
    pan: Text = Field(max_length=20, description="Applicant PAN, for example ABCPE1234F")

    @field_validator("pan")
    @classmethod
    def _pan(cls, value: str) -> str:
        return value.strip().upper()


class ActionIn(_Input):
    remarks: Text | None = Field(default=None, max_length=500, description="Required (5+ characters) to reject")


class ErrorField(BaseModel):
    field: str
    message: str


class ErrorBody(BaseModel):
    code: str
    message: str
    fields: list[ErrorField] = []
    reasons: list[str] = []


class ErrorOut(BaseModel):
    error: ErrorBody


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: Role
    date_of_birth: date | None
    phone: str | None


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserOut


class ProductOut(BaseModel):
    code: ProductCode
    name: str
    min_amount: int
    max_amount: int
    min_tenure_months: int
    max_tenure_months: int
    annual_rate: float


class EmiOut(BaseModel):
    product: ProductCode
    amount: float
    tenure_months: int
    annual_rate: float
    emi: float
    total_interest: float
    total_payable: float


class DocumentOut(BaseModel):
    id: int
    doc_type: DocType
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime


class LoanOut(BaseModel):
    id: int
    reference: str
    customer_id: int
    customer_name: str
    product: ProductCode
    amount: float
    tenure_months: int
    annual_rate: float
    emi: float
    monthly_income: float
    employment_type: EmploymentType
    pan: str
    status: LoanStatus
    credit_score: int | None
    credit_band: str | None
    decision_reasons: list[str]
    decision_remarks: str | None
    recommended_by: str | None
    decided_by: str | None
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    decided_at: datetime | None
    documents: list[DocumentOut]
    allowed_actions: list[str]


class LoanPage(BaseModel):
    items: list[LoanOut]
    total: int
    page: int
    page_size: int


class StatusOut(BaseModel):
    id: int
    reference: str
    status: LoanStatus
    updated_at: datetime


class InstallmentOut(BaseModel):
    number: int
    due_date: date
    payment: float
    principal: float
    interest: float
    balance: float


class ScheduleOut(BaseModel):
    loan_id: int
    reference: str
    emi: float
    total_payment: float
    total_interest: float
    installments: list[InstallmentOut]


class AuditEventOut(BaseModel):
    id: int
    action: str
    from_status: str | None
    to_status: str | None
    remarks: str | None
    actor_name: str
    actor_role: str
    created_at: datetime


class NotificationOut(BaseModel):
    id: int
    message: str
    loan_id: int | None
    is_read: bool
    created_at: datetime


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]


class ProductKpi(BaseModel):
    product: ProductCode
    applications: int
    approved: int
    rejected: int
    approved_amount: float


class DashboardOut(BaseModel):
    product: ProductCode | None
    applications: int
    approved: int
    rejected: int
    pending_approval: int
    under_review: int
    approval_rate: float
    approved_amount: float
    average_approved_amount: float
    by_product: list[ProductKpi]


class HealthOut(BaseModel):
    status: Literal["ok"]
    version: str
    server_date: date
