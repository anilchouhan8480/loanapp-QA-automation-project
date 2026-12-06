"""Load test for LoanPath with pass/fail thresholds (Locust).

A realistic mix: most traffic is anonymous EMI quotes; some signed-in customers list and create
applications. Sign-in and registration are excluded from the thresholds: password hashing is slow
on purpose.

    locust -f perf/locustfile.py --host http://127.0.0.1:8000 --headless -u 20 -r 5 -t 45s

The run exits with code 1 if any threshold is broken, so CI can gate on it.
"""

from __future__ import annotations

import logging
import random
import uuid

from locust import HttpUser, between, events, task

THRESHOLDS = {
    "max_failure_ratio": 0.0,  # functional errors are never acceptable
    "p95_ms": {
        "GET /api/emi": 300,
        "GET /api/products": 300,
        "GET /api/loans": 500,
        "POST /api/loans": 600,
        "GET /api/loans/{id}": 500,
    },
}
PRODUCTS = {
    "PERSONAL": (10_000, 500_000, 6, 60),
    "VEHICLE": (50_000, 1_500_000, 12, 84),
    "EDUCATION": (25_000, 1_000_000, 12, 120),
}


class QuoteVisitor(HttpUser):
    """Anonymous visitor comparing EMI quotes."""

    weight = 3
    wait_time = between(0.5, 2)

    @task(4)
    def emi_quote(self) -> None:
        product = random.choice(list(PRODUCTS))
        low, high, shortest, longest = PRODUCTS[product]
        params = {
            "product": product,
            "amount": random.randint(low, high),
            "tenure_months": random.randint(shortest, longest),
        }
        with self.client.get("/api/emi", params=params, name="GET /api/emi", catch_response=True) as response:
            if response.status_code != 200 or not isinstance(response.json().get("emi"), (int, float)):
                response.failure(f"bad quote: {response.status_code} {response.text[:200]}")

    @task(1)
    def products(self) -> None:
        self.client.get("/api/products", name="GET /api/products")


class Applicant(HttpUser):
    """Signed-in customer working on applications."""

    weight = 1
    wait_time = between(1, 3)

    def on_start(self) -> None:
        email = f"perf.{uuid.uuid4().hex[:12]}@example.com"
        password = "Perf@12345"
        self.client.post(
            "/api/auth/register",
            name="POST /api/auth/register [setup]",
            json={"email": email, "password": password, "full_name": "Perf Tester", "date_of_birth": "1990-01-01"},
        )
        token = self.client.post(
            "/api/auth/login", name="POST /api/auth/login [setup]", json={"email": email, "password": password}
        ).json()["access_token"]
        self.client.headers["Authorization"] = f"Bearer {token}"
        self.loan_ids: list[int] = []

    @task(3)
    def list_loans(self) -> None:
        self.client.get("/api/loans", name="GET /api/loans")

    @task(1)
    def create_draft(self) -> None:
        payload = {
            "product": "PERSONAL",
            "amount": random.randint(10_000, 200_000),
            "tenure_months": 24,
            "monthly_income": 90_000,
            "employment_type": "SALARIED",
            "pan": "ABCPE0480K",
        }
        with self.client.post("/api/loans", json=payload, name="POST /api/loans", catch_response=True) as response:
            if response.status_code == 201:
                self.loan_ids.append(response.json()["id"])
            else:
                response.failure(f"create failed: {response.status_code} {response.text[:200]}")

    @task(2)
    def view_loan(self) -> None:
        if self.loan_ids:
            self.client.get(f"/api/loans/{random.choice(self.loan_ids)}", name="GET /api/loans/{id}")


@events.quitting.add_listener
def enforce_thresholds(environment, **_kwargs) -> None:
    log = logging.getLogger("thresholds")
    problems = []
    total = environment.stats.total
    if total.fail_ratio > THRESHOLDS["max_failure_ratio"]:
        problems.append(f"failure ratio {total.fail_ratio:.2%} > {THRESHOLDS['max_failure_ratio']:.2%}")
    for name, limit in THRESHOLDS["p95_ms"].items():
        entry = next((e for e in environment.stats.entries.values() if e.name == name), None)
        if entry and entry.num_requests:
            p95 = entry.get_response_time_percentile(0.95)
            log.info("%-22s requests=%-5d p95=%4d ms (limit %d ms)", name, entry.num_requests, p95, limit)
            if p95 > limit:
                problems.append(f"{name} p95 {p95:.0f} ms > {limit} ms")
    if problems:
        log.error("Performance thresholds broken: %s", "; ".join(problems))
        environment.process_exit_code = 1
    else:
        log.info(
            "All performance thresholds met (%d requests, %.2f%% failures)", total.num_requests, total.fail_ratio * 100
        )
        environment.process_exit_code = 0
