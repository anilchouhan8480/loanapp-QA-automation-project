"""Binds the Gherkin feature files to pytest. Step definitions live in conftest.py."""

from pytest_bdd import scenarios

scenarios("eligibility.feature", "maker_checker.feature")
