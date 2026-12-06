from __future__ import annotations

from decimal import Decimal

from framework.money import parse_inr

from .base_page import BasePage


class EmiCalculatorPage(BasePage):
    path = "/emi-calculator"

    def calculate(self, product: str, amount, tenure_months) -> None:
        self.page.get_by_label("Loan product").select_option(product)
        self.page.get_by_label("Loan amount").fill(str(amount))
        self.page.get_by_label("Tenure (months)").fill(str(tenure_months))
        self.page.get_by_role("button", name="Calculate EMI").click()

    @property
    def emi_result(self):
        return self.page.get_by_test_id("emi-result")

    def emi(self) -> Decimal:
        return parse_inr(self.emi_result.inner_text())

    def total_interest(self) -> Decimal:
        return parse_inr(self.page.get_by_test_id("emi-total-interest").inner_text())

    def total_payable(self) -> Decimal:
        return parse_inr(self.page.get_by_test_id("emi-total-payable").inner_text())
