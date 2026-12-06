"""KYC document upload and download (US-05)."""

from __future__ import annotations

import hashlib

import allure
import pytest

from framework import workflows
from framework.api.client import expect_status
from framework.contracts import assert_schema
from framework.data import files

pytestmark = [allure.feature("Documents"), pytest.mark.story("US-05")]


@pytest.mark.parametrize(
    ("content", "filename", "sent_type", "detected_type"),
    [
        pytest.param(files.pdf(), "pan-card.pdf", "application/pdf", "application/pdf", id="pdf"),
        pytest.param(files.png(), "pan-card.png", "image/png", "image/png", id="png"),
        pytest.param(files.jpeg(), "pan-card.jpg", "image/jpeg", "image/jpeg", id="jpeg"),
        pytest.param(files.png(), "scan.bin", "application/octet-stream", "image/png", id="png-with-odd-name"),
    ],
)
def test_supported_files_are_stored_with_a_checksum(customer_api, content, filename, sent_type, detected_type):
    loan = workflows.create_draft(customer_api)

    document = expect_status(
        customer_api.upload_document(loan["id"], "PAN_CARD", content, filename, sent_type), 201
    ).json()

    assert_schema(document, "document")
    assert document["content_type"] == detected_type
    assert document["size_bytes"] == len(content)
    assert document["sha256"] == hashlib.sha256(content).hexdigest()


@pytest.mark.parametrize(
    ("size", "status"),
    [(files.MAX_UPLOAD_BYTES, 201), (files.MAX_UPLOAD_BYTES + 1, 413)],
    ids=["exactly-2MB", "2MB-plus-1-byte"],
)
def test_two_megabyte_limit_is_inclusive(customer_api, size, status):
    loan = workflows.create_draft(customer_api)

    response = expect_status(customer_api.upload_document(loan["id"], "INCOME_PROOF", files.pdf(size=size)), status)

    if status == 413:
        assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_empty_file_is_rejected(customer_api):
    loan = workflows.create_draft(customer_api)

    body = expect_status(customer_api.upload_document(loan["id"], "PAN_CARD", b""), 422).json()

    assert "file" in {error["field"] for error in body["error"]["fields"]}


def test_file_type_is_judged_by_content_not_by_name(customer_api):
    loan = workflows.create_draft(customer_api)

    response = customer_api.upload_document(
        loan["id"], "INCOME_PROOF", files.windows_executable(), "payslip.pdf", "application/pdf"
    )

    assert expect_status(response, 415).json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_unknown_document_type_is_rejected(customer_api):
    loan = workflows.create_draft(customer_api)

    expect_status(customer_api.upload_document(loan["id"], "PASSPORT", files.pdf()), 422)


def test_download_returns_the_exact_bytes_as_an_attachment(customer_api):
    loan = workflows.create_draft(customer_api)
    content = files.png()
    document = expect_status(
        customer_api.upload_document(loan["id"], "ADDRESS_PROOF", content, "electricity bill.png", "image/png"), 201
    ).json()

    response = expect_status(customer_api.download_document(loan["id"], document["id"]), 200)

    assert response.content == content
    assert response.headers["Content-Type"] == "image/png"
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert document["filename"] == "electricity bill.png"


def test_path_is_stripped_from_uploaded_file_names(customer_api):
    loan = workflows.create_draft(customer_api)

    document = expect_status(
        customer_api.upload_document(loan["id"], "PAN_CARD", files.pdf(), "..\\..\\windows\\system32\\pan.pdf"), 201
    ).json()

    assert document["filename"] == "pan.pdf"


def test_documents_are_locked_after_submission(customer_api):
    loan = workflows.submitted(customer_api)

    response = expect_status(customer_api.upload_document(loan["id"], "INCOME_PROOF", files.pdf()), 409)

    assert response.json()["error"]["code"] == "NOT_EDITABLE"
