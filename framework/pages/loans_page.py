from __future__ import annotations

from .base_page import BasePage


class LoansPage(BasePage):
    path = "/loans"

    @property
    def rows(self):
        return self.page.get_by_test_id("loan-row")

    def row(self, reference: str):
        return self.page.locator(f"[data-testid='loan-row'][data-reference='{reference}']")

    def open_loan(self, reference: str) -> None:
        self.page.get_by_role("link", name=reference, exact=True).click()
