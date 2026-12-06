"""HTTP client with Allure logging. Secrets (passwords, tokens, cookies) are masked in every report."""

from __future__ import annotations

import json

import allure
import requests

SECRET_HEADERS = {"authorization", "cookie", "set-cookie"}
SECRET_FIELDS = {"password", "confirm_password", "access_token"}
MAX_BODY_CHARS = 4000


def _mask(value):
    if isinstance(value, dict):
        return {k: "***" if k in SECRET_FIELDS else _mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(item) for item in value]
    return value


def _body_text(body: bytes | str | None, content_type: str) -> str:
    if not body:
        return ""
    if "json" in content_type:
        try:
            text = body.decode() if isinstance(body, bytes) else body
            return json.dumps(_mask(json.loads(text)), indent=2, ensure_ascii=False)[:MAX_BODY_CHARS]
        except (ValueError, UnicodeDecodeError):
            pass
    if isinstance(body, bytes) and (
        "multipart" in content_type or not content_type.startswith(("text", "application/x-www"))
    ):
        return f"<{len(body)} bytes of {content_type or 'binary data'}>"
    text = body.decode(errors="replace") if isinstance(body, bytes) else body
    return text[:MAX_BODY_CHARS]


def _headers_text(headers) -> str:
    return "\n".join(f"{k}: {'***' if k.lower() in SECRET_HEADERS else v}" for k, v in headers.items())


def describe(response: requests.Response) -> str:
    """Readable, masked request + response dump (used for Allure and in assertion messages)."""
    request = response.request
    request_type = request.headers.get("Content-Type", "")
    response_type = response.headers.get("Content-Type", "")
    text = (
        f"{request.method} {request.url}\n{_headers_text(request.headers)}\n\n"
        f"{_body_text(request.body, request_type)}\n\n"
        f"--> HTTP {response.status_code} ({response.elapsed.total_seconds() * 1000:.0f} ms)\n"
        f"{_headers_text(response.headers)}\n\n{_body_text(response.content, response_type)}"
    )
    # Hostile-input tests send lone surrogates; escape them so the report file stays valid UTF-8.
    return text.encode("utf-8", errors="backslashreplace").decode("utf-8")


class HttpClient:
    def __init__(self, base_url: str, *, token: str | None = None, timeout: float = 10) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"

    def request(self, method: str, path: str, **kwargs) -> requests.Response:
        kwargs.setdefault("timeout", self.timeout)
        with allure.step(f"{method} {path}"):
            response = self.session.request(method, f"{self.base_url}{path}", **kwargs)
            allure.attach(
                describe(response),
                name=f"{method} {path} -> {response.status_code}",
                attachment_type=allure.attachment_type.TEXT,
            )
        return response

    def get(self, path: str, **kwargs) -> requests.Response:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs) -> requests.Response:
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs) -> requests.Response:
        return self.request("PUT", path, **kwargs)


def expect_status(response: requests.Response, status: int) -> requests.Response:
    """Assert the status code; on failure show the whole (masked) exchange, not just two numbers."""
    if response.status_code != status:
        raise AssertionError(f"Expected HTTP {status}, got {response.status_code}\n\n{describe(response)}")
    return response
