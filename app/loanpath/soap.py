"""SOAP 1.1 endpoint for the mock credit bureau (WSDL at /soap/credit-bureau?wsdl)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from . import bureau

router = APIRouter(include_in_schema=False)
SOAP_PATH = "/soap/credit-bureau"


@router.get(SOAP_PATH)
def wsdl(request: Request) -> Response:
    location = str(request.base_url).rstrip("/") + SOAP_PATH
    return Response(bureau.wsdl(location), media_type="text/xml; charset=utf-8")


@router.post(SOAP_PATH)
async def call(request: Request) -> Response:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > bureau.MAX_REQUEST_BYTES:
            break  # handle_request answers "too large"; no need to read the rest
    status, payload = bureau.handle_request(bytes(body))
    return Response(payload, status_code=status, media_type="text/xml; charset=utf-8")
