from __future__ import annotations

from typing import Self

from playwright.sync_api import Locator, expect

from .base_page import BasePage


class LoanPage(BasePage):
    """Loan details: status, documents, actions (customer and staff), history and schedule."""

    def open_loan(self, loan_id: int, query: str = "") -> Self:
        self.page.goto(f"/loans/{loan_id}{query}")
        return self

    @property
    def reference(self) -> Locator:
        return self.page.get_by_test_id("loan-reference")

    @property
    def status_badge(self) -> Locator:
        return self.page.get_by_test_id("loan-status")

    def expect_status(self, status: str, timeout: float = 10_000) -> None:
        expect(self.status_badge).to_have_attribute("data-status", status, timeout=timeout)

    def loan_id(self) -> int:
        return int(self.page.url.split("/loans/")[1].split("?")[0].split("#")[0])

    # ---- customer
    def upload(self, doc_type_label: str, filename: str, content: bytes, mime_type: str) -> None:
        self.page.get_by_label("Document type").select_option(label=doc_type_label)
        self.page.get_by_label("File").set_input_files({"name": filename, "mimeType": mime_type, "buffer": content})
        self.page.get_by_role("button", name="Upload").click()

    @property
    def documents(self) -> Locator:
        return self.page.get_by_test_id("document")

    def submit_application(self) -> None:
        self.page.get_by_role("button", name="Submit application").click()

    def cancel_application(self) -> None:
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.get_by_role("button", name="Cancel application").click()

    # ---- staff
    def _review(self, button: str, remarks: str, confirm: bool) -> None:
        self.page.get_by_label("Remarks").fill(remarks)
        if confirm:
            self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.get_by_role("button", name=button, exact=True).click()

    def recommend(self, remarks: str = "") -> None:
        self._review("Recommend for approval", remarks, confirm=False)

    def approve(self, remarks: str = "") -> None:
        self._review("Approve", remarks, confirm=True)

    def reject(self, remarks: str) -> None:
        self._review("Reject", remarks, confirm=True)

    def action_button(self, name: str) -> Locator:
        return self.page.get_by_test_id("actions").get_by_role("button", name=name, exact=True)

    # ---- history and schedule
    @property
    def timeline_events(self) -> Locator:
        return self.page.get_by_test_id("timeline-event")

    @property
    def decision_remarks(self) -> Locator:
        return self.page.get_by_test_id("decision-remarks")

    @property
    def schedule_rows(self) -> Locator:
        return self.page.get_by_test_id("schedule-row")

    @property
    def schedule_summary(self) -> Locator:
        return self.page.get_by_test_id("schedule-summary")

    def schedule_page(self, number: int) -> None:
        self.page.get_by_role("navigation", name="Schedule pages").get_by_role(
            "link", name=str(number), exact=True
        ).click()
