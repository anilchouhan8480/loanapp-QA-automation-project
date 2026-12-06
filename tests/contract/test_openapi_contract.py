"""OpenAPI contract tests with Schemathesis: generated requests for every documented operation.

Checks: no 5xx errors, and every response's status code, content type and body match the OpenAPI
document. The suite signs in as a customer, so role-restricted endpoints must document their 403s too.
"""

from __future__ import annotations

import allure
import pytest
import schemathesis
from hypothesis import HealthCheck
from hypothesis import settings as hypothesis_settings
from schemathesis import GenerationMode
from schemathesis.checks import not_a_server_error
from schemathesis.specs.openapi.checks import (
    content_type_conformance,
    response_schema_conformance,
    status_code_conformance,
)

from framework import workflows

pytestmark = allure.feature("OpenAPI contract")
CHECKS = [not_a_server_error, status_code_conformance, content_type_conformance, response_schema_conformance]


@pytest.fixture(scope="session")
def api_schema(settings):
    schema = schemathesis.openapi.from_url(f"{settings.base_url}/openapi.json")
    schema.config.generation.update(modes=[GenerationMode.POSITIVE])
    return schema


@pytest.fixture(scope="session")
def contract_auth(settings, server_today) -> dict:
    customer = workflows.register_customer(settings.base_url, server_today, timeout=settings.timeout)
    workflows.create_draft(customer.api)  # give the generated requests something real to find
    return {"Authorization": customer.api.session.headers["Authorization"]}


schema = schemathesis.pytest.from_fixture("api_schema")


@schema.parametrize()
@hypothesis_settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_api_matches_its_openapi_contract(case, contract_auth):
    case.call_and_validate(headers=contract_auth, checks=CHECKS)
