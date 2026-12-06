from __future__ import annotations

from .base_page import BasePage


class QueuePage(BasePage):
    path = "/queue"

    @property
    def rows(self):
        return self.page.get_by_test_id("queue-row")

    @property
    def empty_message(self):
        return self.page.get_by_test_id("queue-empty")

    def references(self) -> list[str]:
        return [row.get_attribute("data-reference") for row in self.rows.all()]

    def search(self, text: str) -> None:
        self.page.get_by_label("Search by reference").fill(text)
        self.page.get_by_role("button", name="Search").click()

    def open_loan(self, reference: str) -> None:
        self.page.get_by_role("link", name=reference, exact=True).click()
