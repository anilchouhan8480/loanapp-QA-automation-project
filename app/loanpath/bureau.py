"""Mock credit bureau: the "external" system LoanPath calls for credit scores.

It is used in-process by the credit check and is also published as a SOAP 1.1 web service
(document/literal) so the SOAP layer of the test suite has a real WSDL to work with.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from lxml import etree

from . import rules

NS = "http://loanpath.example/creditbureau"
SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
MAX_REQUEST_BYTES = 64 * 1024

# Hardened parser: no entity expansion, no DTD loading, no network access (blocks XXE and billion laughs).
_PARSER = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False)


@dataclass(frozen=True)
class CreditReport:
    pan: str
    score: int
    band: str
    report_id: str


def get_credit_report(pan: str) -> CreditReport:
    pan = pan.strip().upper()
    if not rules.PAN_RE.fullmatch(pan):
        raise ValueError("Invalid PAN: expected 5 letters, 4 digits and 1 letter")
    score = rules.credit_score(pan)
    report_id = "CB-" + hashlib.sha256(pan.encode()).hexdigest()[:10].upper()
    return CreditReport(pan, score, rules.credit_band(score), report_id)


WSDL_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<definitions name="CreditBureau" targetNamespace="{ns}"
    xmlns="http://schemas.xmlsoap.org/wsdl/"
    xmlns:soap="http://schemas.xmlsoap.org/wsdl/soap/"
    xmlns:tns="{ns}"
    xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <types>
    <xsd:schema targetNamespace="{ns}" elementFormDefault="qualified">
      <xsd:element name="GetCreditScoreRequest">
        <xsd:complexType>
          <xsd:sequence>
            <xsd:element name="pan" type="xsd:string"/>
          </xsd:sequence>
        </xsd:complexType>
      </xsd:element>
      <xsd:element name="GetCreditScoreResponse">
        <xsd:complexType>
          <xsd:sequence>
            <xsd:element name="pan" type="xsd:string"/>
            <xsd:element name="score" type="xsd:int"/>
            <xsd:element name="band" type="xsd:string"/>
            <xsd:element name="reportId" type="xsd:string"/>
          </xsd:sequence>
        </xsd:complexType>
      </xsd:element>
    </xsd:schema>
  </types>
  <message name="GetCreditScoreInput">
    <part name="parameters" element="tns:GetCreditScoreRequest"/>
  </message>
  <message name="GetCreditScoreOutput">
    <part name="parameters" element="tns:GetCreditScoreResponse"/>
  </message>
  <portType name="CreditBureauPortType">
    <operation name="GetCreditScore">
      <input message="tns:GetCreditScoreInput"/>
      <output message="tns:GetCreditScoreOutput"/>
    </operation>
  </portType>
  <binding name="CreditBureauBinding" type="tns:CreditBureauPortType">
    <soap:binding style="document" transport="http://schemas.xmlsoap.org/soap/http"/>
    <operation name="GetCreditScore">
      <soap:operation soapAction="{ns}/GetCreditScore"/>
      <input><soap:body use="literal"/></input>
      <output><soap:body use="literal"/></output>
    </operation>
  </binding>
  <service name="CreditBureauService">
    <port name="CreditBureauPort" binding="tns:CreditBureauBinding">
      <soap:address location="{location}"/>
    </port>
  </service>
</definitions>
"""


def wsdl(location: str) -> str:
    return WSDL_TEMPLATE.format(ns=NS, location=location)


def _envelope(payload: etree._Element) -> bytes:
    envelope = etree.Element(f"{{{SOAP_NS}}}Envelope", nsmap={"soap": SOAP_NS})
    etree.SubElement(envelope, f"{{{SOAP_NS}}}Body").append(payload)
    return etree.tostring(envelope, xml_declaration=True, encoding="UTF-8")


def fault(code: str, message: str) -> bytes:
    element = etree.Element(f"{{{SOAP_NS}}}Fault")
    etree.SubElement(element, "faultcode").text = f"soap:{code}"
    etree.SubElement(element, "faultstring").text = message
    return _envelope(element)


def handle_request(body: bytes) -> tuple[int, bytes]:
    """Process one SOAP request. Returns (http_status, response_xml); faults use HTTP 500 as SOAP 1.1 requires."""
    if len(body) > MAX_REQUEST_BYTES:
        return 500, fault("Client", "Request is too large")
    try:
        root = etree.fromstring(body, parser=_PARSER)
    except etree.XMLSyntaxError:
        return 500, fault("Client", "Request is not well-formed XML")
    if root.getroottree().docinfo.doctype:
        return 500, fault("Client", "DTDs are not allowed")
    soap_body = root.find(f"{{{SOAP_NS}}}Body")
    if root.tag != f"{{{SOAP_NS}}}Envelope" or soap_body is None:
        return 500, fault("Client", "Expected a SOAP 1.1 Envelope with a Body")
    request = soap_body.find(f"{{{NS}}}GetCreditScoreRequest")
    if request is None:
        return 500, fault("Client", "Unknown operation; only GetCreditScore is supported")
    pan_element = request.find(f"{{{NS}}}pan")
    pan = pan_element.text if pan_element is not None and pan_element.text else ""
    try:
        report = get_credit_report(pan)
    except ValueError as exc:
        return 500, fault("Client", str(exc))

    response = etree.Element(f"{{{NS}}}GetCreditScoreResponse", nsmap={"tns": NS})
    for name, value in (
        ("pan", report.pan),
        ("score", report.score),
        ("band", report.band),
        ("reportId", report.report_id),
    ):
        etree.SubElement(response, f"{{{NS}}}{name}").text = str(value)
    return 200, _envelope(response)
