from __future__ import annotations

from pathlib import Path

from .base_page import BasePage


class DashboardPage(BasePage):
    path = "/dashboard"

    def kpi(self, name: str) -> str:
        """name: applications, approved, rejected, pending, under-review, approval-rate, approved-amount,
        average-amount."""
        return self.page.get_by_test_id(f"kpi-{name}").inner_text().strip()

    def filter_by_product(self, product_code: str) -> None:
        self.page.get_by_label("Product", exact=True).select_option(product_code)
        self.page.get_by_role("button", name="Apply filter").click()

    def download_csv(self) -> str:
        with self.page.expect_download() as download_info:
            self.page.get_by_role("link", name="Download CSV").click()
        return Path(download_info.value.path()).read_text(encoding="utf-8")
