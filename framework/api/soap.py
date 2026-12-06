"""SOAP client for the credit bureau, generated at runtime from its WSDL by zeep."""

from __future__ import annotations

import allure
import requests
from zeep import Client, Settings
from zeep.transports import Transport

SOAP_PATH = "/soap/credit-bureau"


class CreditBureauClient:
    def __init__(self, base_url: str, timeout: float = 10) -> None:
        self.endpoint = f"{base_url.rstrip('/')}{SOAP_PATH}"
        transport = Transport(session=requests.Session(), timeout=timeout, operation_timeout=timeout)
        self.client = Client(f"{self.endpoint}?wsdl", transport=transport, settings=Settings(strict=True))

    def get_credit_score(self, pan: str):
        """Returns zeep's typed response (pan, score, band, reportId). SOAP faults raise zeep.exceptions.Fault."""
        with allure.step(f"SOAP GetCreditScore(pan={pan})"):
            result = self.client.service.GetCreditScore(pan=pan)
            allure.attach(str(result), name="GetCreditScore response", attachment_type=allure.attachment_type.TEXT)
            return result

    def operations(self) -> list[str]:
        service = next(iter(self.client.wsdl.services.values()))
        port = next(iter(service.ports.values()))
        return sorted(port.binding._operations)


def raw_soap_call(base_url: str, envelope: str | bytes, timeout: float = 10) -> requests.Response:
    """Send hand-written XML, for negative tests a generated client would refuse to send."""
    with allure.step("Raw SOAP request"):
        allure.attach(
            envelope if isinstance(envelope, str) else envelope.decode(errors="replace"),
            name="request.xml",
            attachment_type=allure.attachment_type.XML,
        )
        response = requests.post(
            f"{base_url.rstrip('/')}{SOAP_PATH}",
            data=envelope,
            timeout=timeout,
            headers={
                "Content-Type": "text/xml; charset=utf-8",
                "SOAPAction": "http://loanpath.example/creditbureau/GetCreditScore",
            },
        )
        allure.attach(
            response.text,
            name=f"response.xml (HTTP {response.status_code})",
            attachment_type=allure.attachment_type.XML,
        )
        return response
