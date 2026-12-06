"""SOAP credit bureau: generated client from the WSDL, plus hand-written negative requests."""

from __future__ import annotations

import allure
import pytest
from lxml import etree
from zeep.exceptions import Fault

from framework.api.soap import CreditBureauClient, raw_soap_call
from framework.data.factories import pan_with_score

pytestmark = [allure.feature("SOAP credit bureau"), pytest.mark.story("US-07")]

SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
REQUEST = """<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" xmlns:cb="http://loanpath.example/creditbureau">
  <soap:Body><cb:GetCreditScoreRequest><cb:pan>{pan}</cb:pan></cb:GetCreditScoreRequest></soap:Body>
</soap:Envelope>"""


@pytest.fixture(scope="module")
def bureau(settings) -> CreditBureauClient:
    return CreditBureauClient(settings.base_url, timeout=settings.timeout)


def _fault_string(response) -> str:
    root = etree.fromstring(response.content)
    return root.find(f"{{{SOAP_NS}}}Body/{{{SOAP_NS}}}Fault/faultstring").text


def test_wsdl_describes_the_get_credit_score_operation(bureau):
    assert bureau.operations() == ["GetCreditScore"]


@pytest.mark.parametrize(
    ("score", "band"),
    [
        (300, "POOR"),
        (649, "POOR"),
        (650, "FAIR"),
        (699, "FAIR"),
        (700, "GOOD"),
        (749, "GOOD"),
        (750, "EXCELLENT"),
        (900, "EXCELLENT"),
    ],
)
def test_score_and_band_follow_the_scoring_rules(bureau, score, band):
    pan = pan_with_score(score)

    report = bureau.get_credit_score(pan)

    assert (report.pan, report.score, report.band) == (pan, score, band)
    assert report.reportId.startswith("CB-")
    assert len(report.reportId) == 13


def test_same_pan_always_gets_the_same_report(bureau):
    pan = pan_with_score(720)

    assert bureau.get_credit_score(pan).reportId == bureau.get_credit_score(pan).reportId


def test_lower_case_pan_is_normalised(bureau):
    pan = pan_with_score(720)

    assert bureau.get_credit_score(pan.lower()).pan == pan


@pytest.mark.parametrize("pan", ["", "ABCDE1234", "ABCDE12345", "12345ABCDE"])
def test_invalid_pan_returns_a_client_fault(bureau, pan):
    with pytest.raises(Fault) as fault:
        bureau.get_credit_score(pan)

    assert fault.value.code.endswith("Client")
    assert "Invalid PAN" in fault.value.message


@pytest.mark.parametrize(
    ("body", "message"),
    [
        pytest.param("this is not xml", "not well-formed", id="not-xml"),
        pytest.param("<hello/>", "SOAP 1.1 Envelope", id="not-a-soap-envelope"),
        pytest.param(
            f'<soap:Envelope xmlns:soap="{SOAP_NS}"><soap:Body><Ping/></soap:Body></soap:Envelope>',
            "Unknown operation",
            id="unknown-operation",
        ),
    ],
)
def test_malformed_requests_get_soap_faults(settings, body, message):
    response = raw_soap_call(settings.base_url, body)

    assert response.status_code == 500  # SOAP 1.1 sends faults with HTTP 500
    assert response.headers["Content-Type"].startswith("text/xml")
    assert message in _fault_string(response)


@pytest.mark.story("US-07")
def test_external_entities_are_never_resolved(settings):
    """XXE: a DOCTYPE that tries to read a local file must be refused, and nothing may leak."""
    attack = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///C:/Windows/win.ini">]>' + REQUEST.split(
        "?>", 1
    )[1].replace("{pan}", "&xxe;")

    response = raw_soap_call(settings.base_url, attack)

    assert response.status_code == 500
    assert _fault_string(response) == "DTDs are not allowed"
    assert "[fonts]" not in response.text
    assert "for 16-bit app support" not in response.text


def test_oversized_request_is_refused(settings):
    response = raw_soap_call(settings.base_url, REQUEST.replace("{pan}", "A" * 70_000))

    assert response.status_code == 500
    assert _fault_string(response) == "Request is too large"
