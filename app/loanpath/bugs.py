"""Bug flags for the bug hunt.

Each flag switches on one realistic defect. The test suite never reads these flags: the bug hunt
starts the app with LOANPATH_BUGS=<flag> and checks whether the normal suite notices.
"""

from __future__ import annotations

from .config import settings

CATALOG: dict[str, str] = {
    "emi_rounding": "EMI is rounded down to the whole rupee instead of to the paisa",
    "tenure_max_exclusive": "The maximum tenure is treated as exclusive (60 months rejected for a personal loan)",
    "age_by_year_only": "Applicant age is computed from the birth year only",
    "pan_any_holder": "PANs of companies and firms are accepted for personal applicants",
    "idor_loan_read": "A customer can open another customer's loan application",
    "officer_can_approve": "Loan officers can give the final approval",
    "approve_without_recommendation": "A manager can approve a loan that no officer has recommended",
    "submit_without_pan": "An application can be submitted without a PAN card document",
    "schedule_short": "The EMI schedule is generated one installment short",
    "kpi_counts_rejected": "The dashboard's approved amount also counts rejected loans",
    "remarks_unescaped": "Review remarks are rendered as raw HTML (stored XSS)",
    "status_poll_stops": "The loan page stops polling, so the status never updates without a reload",
    "emi_as_string": "The EMI API returns amounts as strings (contract break)",
    "income_label_missing": "The income field on the apply form has no label",
    "reject_not_audited": "Rejections are not written to the audit trail",
}

_unknown = settings.bugs - CATALOG.keys()
if _unknown:
    raise RuntimeError(f"Unknown LOANPATH_BUGS: {', '.join(sorted(_unknown))}")


def active(name: str) -> bool:
    if name not in CATALOG:
        raise KeyError(name)
    return name in settings.bugs
