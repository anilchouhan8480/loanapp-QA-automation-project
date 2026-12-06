"""Manager dashboard in the browser (US-14). Reads global numbers, so it runs serially."""

from __future__ import annotations

import allure
import pytest
from playwright.sync_api import expect

from framework.money import format_inr, to_decimal
from framework.pages import DashboardPage
from framework.waits import wait_until

pytestmark = [allure.feature("Dashboard (UI)"), pytest.mark.serial, pytest.mark.story("US-14")]


def _settled(manager_api) -> None:
    wait_until(
        lambda: manager_api.list_loans(status="SUBMITTED").json()["total"] == 0,
        timeout=30,
        message="pending credit checks to finish",
    )


def _expect_kpis(dashboard: DashboardPage, kpis: dict) -> None:
    expect(dashboard.page.get_by_test_id("kpi-applications")).to_have_text(str(kpis["applications"]))
    expect(dashboard.page.get_by_test_id("kpi-approved")).to_have_text(str(kpis["approved"]))
    expect(dashboard.page.get_by_test_id("kpi-rejected")).to_have_text(str(kpis["rejected"]))
    expect(dashboard.page.get_by_test_id("kpi-pending")).to_have_text(str(kpis["pending_approval"]))
    expect(dashboard.page.get_by_test_id("kpi-approval-rate")).to_have_text(f"{kpis['approval_rate']:.2f}%")
    expect(dashboard.page.get_by_test_id("kpi-approved-amount")).to_have_text(
        format_inr(to_decimal(kpis["approved_amount"]))
    )


def test_dashboard_shows_the_same_numbers_as_the_api(manager_page, manager_api):
    _settled(manager_api)

    dashboard = DashboardPage(manager_page).open()

    _expect_kpis(dashboard, manager_api.dashboard().json())


def test_product_filter_and_csv_download(manager_page, manager_api):
    _settled(manager_api)
    dashboard = DashboardPage(manager_page).open()

    dashboard.filter_by_product("VEHICLE")
    _expect_kpis(dashboard, manager_api.dashboard("VEHICLE").json())
    downloaded = dashboard.download_csv()

    assert downloaded == manager_api.loans_csv(product="VEHICLE").text
