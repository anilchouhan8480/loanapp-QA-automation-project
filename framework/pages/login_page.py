from __future__ import annotations

from .base_page import BasePage


class LoginPage(BasePage):
    path = "/login"

    @property
    def error(self):
        return self.page.get_by_test_id("login-error")

    def sign_in(self, email: str, password: str) -> None:
        self.page.get_by_label("Email").fill(email)
        self.page.get_by_label("Password").fill(password)
        self.page.get_by_role("button", name="Sign in").click()
