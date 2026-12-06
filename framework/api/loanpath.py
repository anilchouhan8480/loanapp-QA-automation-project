"""LoanPath REST API client: one method per endpoint. Methods return the raw response so tests
can check status codes, headers and bodies; arrangement helpers live in framework.workflows."""

from __future__ import annotations

import requests

from .client import HttpClient, expect_status


class LoanPathApi(HttpClient):
    # ---- auth
    def register(self, profile: dict) -> requests.Response:
        return self.post("/api/auth/register", json=profile)

    def login(self, email: str, password: str) -> requests.Response:
        return self.post("/api/auth/login", json={"email": email, "password": password})

    def token_for(self, email: str, password: str) -> str:
        return expect_status(self.login(email, password), 200).json()["access_token"]

    def signed_in_as(self, email: str, password: str) -> LoanPathApi:
        return LoanPathApi(self.base_url, token=self.token_for(email, password), timeout=self.timeout)

    def me(self) -> requests.Response:
        return self.get("/api/me")

    def health(self) -> requests.Response:
        return self.get("/health")

    # ---- calculator
    def products(self) -> requests.Response:
        return self.get("/api/products")

    def emi(self, product: str, amount, tenure_months) -> requests.Response:
        return self.get("/api/emi", params={"product": product, "amount": amount, "tenure_months": tenure_months})

    # ---- loans
    def list_loans(self, **params) -> requests.Response:
        return self.get("/api/loans", params=params)

    def create_loan(self, payload: dict) -> requests.Response:
        return self.post("/api/loans", json=payload)

    def get_loan(self, loan_id: int) -> requests.Response:
        return self.get(f"/api/loans/{loan_id}")

    def update_loan(self, loan_id: int, payload: dict) -> requests.Response:
        return self.put(f"/api/loans/{loan_id}", json=payload)

    def loan_status(self, loan_id: int) -> requests.Response:
        return self.get(f"/api/loans/{loan_id}/status")

    def upload_document(
        self,
        loan_id: int,
        doc_type: str,
        content: bytes,
        filename: str = "document.pdf",
        content_type: str = "application/pdf",
    ) -> requests.Response:
        return self.post(
            f"/api/loans/{loan_id}/documents",
            data={"doc_type": doc_type},
            files={"file": (filename, content, content_type)},
        )

    def download_document(self, loan_id: int, document_id: int) -> requests.Response:
        return self.get(f"/api/loans/{loan_id}/documents/{document_id}")

    # ---- workflow
    def submit(self, loan_id: int) -> requests.Response:
        return self.post(f"/api/loans/{loan_id}/submit")

    def act(self, loan_id: int, action: str, remarks: str | None = None) -> requests.Response:
        """cancel / recommend / reject / approve."""
        body = {"remarks": remarks} if remarks is not None else None
        return self.post(f"/api/loans/{loan_id}/{action}", json=body)

    def schedule(self, loan_id: int) -> requests.Response:
        return self.get(f"/api/loans/{loan_id}/schedule")

    def history(self, loan_id: int) -> requests.Response:
        return self.get(f"/api/loans/{loan_id}/history")

    # ---- notifications and reports
    def notifications(self) -> requests.Response:
        return self.get("/api/notifications")

    def mark_notifications_read(self) -> requests.Response:
        return self.post("/api/notifications/read")

    def dashboard(self, product: str | None = None) -> requests.Response:
        return self.get("/api/dashboard", params={"product": product} if product else None)

    def loans_csv(self, **params) -> requests.Response:
        return self.get("/api/reports/loans.csv", params=params)
