"""Manager dashboard and CSV export (US-14).

These tests read global numbers, so they are marked `serial` and run after the parallel run
(-m serial -n 0). Two kinds of oracle: an independent SQL query, and before/after deltas.
"""

from __future__ import annotations

import csv
import io
from decimal import ROUND_HALF_UP, Decimal

import allure
import pytest

from framework import workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.money import paise_to_rupees, to_decimal
from framework.waits import wait_until

pytestmark = [allure.feature("Dashboard and export"), pytest.mark.serial, pytest.mark.story("US-14")]


def _settled(db) -> None:
    """Wait until no credit check is pending, so the numbers can't move while we compare them."""
    wait_until(
        lambda: db.scalar("SELECT COUNT(*) AS n FROM loans WHERE status = 'SUBMITTED'") == 0,
        timeout=30,
        message="pending credit checks to finish",
    )


def _expected_kpis(db, product: str | None) -> dict:
    product_filter = "AND product = :product" if product else ""
    rows = db.rows(
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(amount_paise), 0) AS amount FROM loans "
        f"WHERE submitted_at IS NOT NULL {product_filter} GROUP BY status",
        product=product,
    )
    count = {row["status"]: row["n"] for row in rows}
    approved_amount = int(next((row["amount"] for row in rows if row["status"] == "APPROVED"), 0))
    approved, rejected = count.get("APPROVED", 0), count.get("REJECTED", 0)
    rate = (
        (Decimal(approved * 100) / (approved + rejected)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        if approved + rejected
        else Decimal("0.00")
    )
    average = (Decimal(approved_amount) / approved).quantize(Decimal(1), ROUND_HALF_UP) if approved else 0
    return {
        "applications": sum(count.values()),
        "approved": approved,
        "rejected": rejected,
        "pending_approval": count.get("PENDING_APPROVAL", 0),
        "under_review": count.get("UNDER_REVIEW", 0),
        "approval_rate": rate,
        "approved_amount": paise_to_rupees(approved_amount),
        "average_approved_amount": paise_to_rupees(int(average)),
    }


def _actual_kpis(body: dict) -> dict:
    return {
        "applications": body["applications"],
        "approved": body["approved"],
        "rejected": body["rejected"],
        "pending_approval": body["pending_approval"],
        "under_review": body["under_review"],
        "approval_rate": to_decimal(body["approval_rate"]).quantize(Decimal("0.01")),
        "approved_amount": to_decimal(body["approved_amount"]).quantize(Decimal("0.01")),
        "average_approved_amount": to_decimal(body["average_approved_amount"]).quantize(Decimal("0.01")),
    }


@pytest.mark.parametrize(
    "product", [None, "PERSONAL", "VEHICLE", "EDUCATION"], ids=["all", "personal", "vehicle", "education"]
)
def test_dashboard_matches_an_independent_sql_query(manager_api, db, product):
    _settled(db)

    body = expect_status(manager_api.dashboard(product), 200).json()

    assert_schema(body, "dashboard")
    assert _actual_kpis(body) == _expected_kpis(db, product)


def test_approving_adds_exactly_that_loan_and_rejecting_adds_nothing(
    customer_api, officer_api, manager_api, credit_check_timeout
):
    to_approve = workflows.pending_approval(customer_api, officer_api, timeout=credit_check_timeout, amount=123_000)
    to_reject = workflows.pending_approval(customer_api, officer_api, timeout=credit_check_timeout, amount=45_000)
    before = manager_api.dashboard().json()

    expect_status(manager_api.act(to_approve["id"], "approve"), 200)
    expect_status(manager_api.act(to_reject["id"], "reject", "Policy limit for this customer reached."), 200)
    after = manager_api.dashboard().json()

    assert after["approved"] - before["approved"] == 1
    assert after["rejected"] - before["rejected"] == 1
    assert to_decimal(after["approved_amount"]) - to_decimal(before["approved_amount"]) == Decimal("123000")


def test_csv_export_matches_the_database(manager_api, db):
    _settled(db)

    response = expect_status(manager_api.loans_csv(), 200)

    assert response.headers["Content-Type"].startswith("text/csv")
    exported = list(csv.DictReader(io.StringIO(response.text)))
    stored = db.rows(
        "SELECT reference, product, status, amount_paise, emi_paise, tenure_months FROM loans "
        "WHERE submitted_at IS NOT NULL ORDER BY id"
    )
    assert [
        (r["reference"], r["product"], r["status"], Decimal(r["amount"]), Decimal(r["emi"]), int(r["tenure_months"]))
        for r in exported
    ] == [
        (
            r["reference"],
            r["product"],
            r["status"],
            paise_to_rupees(r["amount_paise"]),
            paise_to_rupees(r["emi_paise"]),
            r["tenure_months"],
        )
        for r in stored
    ]


def test_csv_export_can_be_filtered(manager_api, db):
    _settled(db)

    rows = list(csv.DictReader(io.StringIO(manager_api.loans_csv(product="VEHICLE", status="APPROVED").text)))

    expected = db.scalar(
        "SELECT COUNT(*) AS n FROM loans WHERE submitted_at IS NOT NULL AND product = 'VEHICLE' AND status = 'APPROVED'"
    )
    assert len(rows) == expected
    assert all((row["product"], row["status"]) == ("VEHICLE", "APPROVED") for row in rows)
