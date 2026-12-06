from __future__ import annotations

from typing import Self

from playwright.sync_api import Locator, Page


class BasePage:
    path = "/"

    def __init__(self, page: Page) -> None:
        self.page = page

    def open(self, query: str = "") -> Self:
        self.page.goto(self.path + query)
        return self

    @property
    def flash(self) -> Locator:
        return self.page.get_by_test_id("flash")

    @property
    def signed_in_user(self) -> Locator:
        return self.page.get_by_test_id("user-name")

    @property
    def unread_count(self) -> Locator:
        return self.page.get_by_test_id("unread-count")

    @property
    def error_page(self) -> Locator:
        return self.page.get_by_test_id("error-page")

    def field_error(self, field: str) -> Locator:
        return self.page.get_by_test_id(f"error-{field}")

    def sign_out(self) -> None:
        self.page.get_by_role("button", name="Sign out").click()
