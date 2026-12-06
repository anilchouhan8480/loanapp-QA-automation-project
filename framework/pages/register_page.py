from __future__ import annotations

from .base_page import BasePage


class RegisterPage(BasePage):
    path = "/register"

    def register(self, profile: dict, *, confirm_password: str | None = None) -> None:
        page = self.page
        page.get_by_label("Full name").fill(profile["full_name"])
        page.get_by_label("Email").fill(profile["email"])
        page.get_by_label("Password", exact=True).fill(profile["password"])
        page.get_by_label("Confirm password").fill(confirm_password or profile["password"])
        page.get_by_label("Date of birth").fill(profile["date_of_birth"])
        page.get_by_label("Mobile number").fill(profile.get("phone") or "")
        page.get_by_role("button", name="Create account").click()
