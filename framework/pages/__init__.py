"""Page objects. Locators prefer what a user sees (labels, roles); data-testid covers the rest."""

from .apply_page import ApplyPage
from .dashboard_page import DashboardPage
from .emi_calculator_page import EmiCalculatorPage
from .loan_page import LoanPage
from .loans_page import LoansPage
from .login_page import LoginPage
from .notifications_page import NotificationsPage
from .queue_page import QueuePage
from .register_page import RegisterPage

__all__ = [
    "ApplyPage",
    "DashboardPage",
    "EmiCalculatorPage",
    "LoanPage",
    "LoansPage",
    "LoginPage",
    "NotificationsPage",
    "QueuePage",
    "RegisterPage",
]
