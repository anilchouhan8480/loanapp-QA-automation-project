from __future__ import annotations

from .base_page import BasePage


class ApplyPage(BasePage):
    path = "/loans/new"

    @property
    def emi_preview(self):
        return self.page.get_by_test_id("emi-preview")

    def fill(self, request: dict) -> None:
        page = self.page
        page.get_by_label("Loan product").select_option(request["product"])
        page.get_by_label("Loan amount").fill(str(request["amount"]))
        page.get_by_label("Tenure (months)").fill(str(request["tenure_months"]))
        page.get_by_label("Monthly income").fill(str(request["monthly_income"]))
        page.get_by_label("Employment type").select_option(request["employment_type"])
        page.get_by_label("PAN", exact=True).fill(request["pan"])

    def save_draft(self) -> None:
        self.page.get_by_role("button", name="Save draft").click()

    def apply(self, request: dict) -> None:
        self.fill(request)
        self.save_draft()
