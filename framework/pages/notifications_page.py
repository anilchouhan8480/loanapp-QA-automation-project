from __future__ import annotations

from .base_page import BasePage


class NotificationsPage(BasePage):
    path = "/notifications"

    @property
    def items(self):
        return self.page.get_by_test_id("notification")
