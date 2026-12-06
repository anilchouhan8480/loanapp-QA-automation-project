"""Data integrity checks straight in the database (read-only connection)."""

from __future__ import annotations

from datetime import date

import allure
import pytest

from framework import oracles, workflows
from framework.api.client import expect_status
from framework.data import files

pytestmark = allure.feature("Data integrity")


@pytest.mark.story("US-04")
def test_money_is_stored_as_integer_paise(customer_api, db):
    loan = workflows.create_draft(
        customer_api, product="EDUCATION", amount=777_777, tenure_months=99, monthly_income=90_000
    )

    row = db.loan(loan["id"])

    assert (row["amount_paise"], row["monthly_income_paise"], row["annual_rate_bps"]) == (77_777_700, 9_000_000, 1050)
    assert row["emi_paise"] == oracles.emi_paise(77_777_700, oracles.PRODUCT_RATES["EDUCATION"], 99)
    assert all(isinstance(row[column], int) for column in ("amount_paise", "emi_paise", "monthly_income_paise"))


@pytest.mark.story("US-10")
def test_installments_are_complete_and_consistent(customer_api, officer_api, manager_api, db, credit_check_timeout):
    loan = workflows.approved(
        customer_api, officer_api, manager_api, timeout=credit_check_timeout, amount=250_000, tenure_months=24
    )

    rows = db.installments(loan["id"])
    stored = db.loan(loan["id"])

    assert [row["number"] for row in rows] == list(range(1, 25))
    assert sum(row["principal_paise"] for row in rows) == stored["amount_paise"]
    assert all(row["payment_paise"] == row["principal_paise"] + row["interest_paise"] for row in rows)
    assert rows[-1]["balance_paise"] == 0
    due_dates = [date.fromisoformat(str(row["due_date"])[:10]) for row in rows]
    assert due_dates == sorted(set(due_dates)), "one installment per month, in order"


@pytest.mark.story("US-13")
def test_every_status_change_has_an_audit_row(customer_api, officer_api, manager_api, db, credit_check_timeout):
    loan = workflows.approved(customer_api, officer_api, manager_api, timeout=credit_check_timeout)

    events = db.audit_events(loan["id"])

    status_changes = [(e["from_status"], e["to_status"]) for e in events if e["from_status"] != e["to_status"]]
    assert status_changes == [
        (None, "DRAFT"),
        ("DRAFT", "SUBMITTED"),
        ("SUBMITTED", "UNDER_REVIEW"),
        ("UNDER_REVIEW", "PENDING_APPROVAL"),
        ("PENDING_APPROVAL", "APPROVED"),
    ]
    assert db.loan(loan["id"])["status"] == events[-1]["to_status"]


@pytest.mark.story("US-13")
def test_rejection_is_stored_in_the_audit_trail(customer_api, officer_api, db, credit_check_timeout):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)
    expect_status(officer_api.act(loan["id"], "reject", "Employment could not be verified."), 200)

    officer_id = db.scalar("SELECT id FROM users WHERE email = 'officer@loanpath.test'")
    rejected = db.rows(
        "SELECT actor_id, remarks FROM audit_events WHERE loan_id = :id AND action = 'REJECTED'", id=loan["id"]
    )

    assert rejected == [{"actor_id": officer_id, "remarks": "Employment could not be verified."}]


@pytest.mark.story("US-02")
def test_passwords_are_stored_as_salted_hashes(make_customer, db):
    first = make_customer(password="Same@Pass123")
    second = make_customer(password="Same@Pass123")

    hashes = [db.scalar("SELECT password_hash FROM users WHERE id = :id", id=c.id) for c in (first, second)]

    assert all(h.startswith("pbkdf2_sha256$") and "Same@Pass123" not in h for h in hashes)
    assert hashes[0] != hashes[1], "identical passwords must get different salts"


@pytest.mark.story("US-05")
def test_uploaded_bytes_and_checksum_are_stored(customer_api, db):
    loan = workflows.create_draft(customer_api)
    content = files.png()
    document = expect_status(
        customer_api.upload_document(loan["id"], "PAN_CARD", content, "pan.png", "image/png"), 201
    ).json()

    row = db.row("SELECT content, sha256, size_bytes, content_type FROM documents WHERE id = :id", id=document["id"])

    assert bytes(row["content"]) == content
    assert (row["sha256"], row["size_bytes"], row["content_type"]) == (document["sha256"], len(content), "image/png")


@pytest.mark.story("US-04")
def test_api_and_database_agree(customer_api, db, credit_check_timeout):
    loan = workflows.under_review(customer_api, timeout=credit_check_timeout)

    row = db.loan(loan["id"])

    assert (row["reference"], row["status"], row["credit_score"], row["pan"]) == (
        loan["reference"],
        loan["status"],
        loan["credit_score"],
        loan["pan"],
    )
    assert row["amount_paise"] == round(loan["amount"] * 100)
    assert row["emi_paise"] == round(loan["emi"] * 100)


def test_loan_references_are_unique(db):
    duplicates = db.rows("SELECT reference, COUNT(*) AS n FROM loans GROUP BY reference HAVING COUNT(*) > 1")

    assert duplicates == []


def test_no_orphan_rows(db):
    orphans = db.scalar(
        "SELECT (SELECT COUNT(*) FROM documents d LEFT JOIN loans l ON l.id = d.loan_id WHERE l.id IS NULL)"
        " + (SELECT COUNT(*) FROM installments i LEFT JOIN loans l ON l.id = i.loan_id WHERE l.id IS NULL)"
        " + (SELECT COUNT(*) FROM audit_events a LEFT JOIN loans l ON l.id = a.loan_id WHERE l.id IS NULL)"
        " AS orphans"
    )

    assert orphans == 0
