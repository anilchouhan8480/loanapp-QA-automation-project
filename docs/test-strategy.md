# Test strategy

## What we are protecting

LoanPath moves money. The costly failures are:

1. **Wrong money**: an EMI or schedule that is off by a paisa, every month, for every customer.
2. **Wrong person**: a customer reading someone else's application (privacy), or one person approving
   a loan alone (the maker-checker control).
3. **Wrong decision**: an ineligible applicant accepted, or an eligible one refused, at a boundary.
4. **No trail**: a decision that the audit trail can't explain.

The strategy puts the most and the cheapest tests where those risks are.

## Test pyramid

| Layer | Tool | Tests | Why this layer |
|---|---|---|---|
| Framework unit tests | pytest | 41 | The oracle, data factories and helpers judge the app, so they are tested first |
| API | pytest + requests + JSON Schema | 238 | Fast, exact, parallel: business rules, boundaries, permission matrix |
| Database | SQLAlchemy (read-only) | 9 | Facts the API can't show: integer paise, audit rows, salted hashes, orphans |
| SOAP | zeep + raw XML | 20 | The credit bureau integration, including faults and XXE |
| Security | pytest (+ Playwright for XSS) | 82 | Auth on every endpoint, IDOR, tokens, headers, injection, stored XSS |
| Contract | Schemathesis | 1 test, 24 operations | Generated requests: no 5xx and every response matches the OpenAPI document |
| BDD | pytest-bdd (Gherkin) | 12 scenarios | Rules in language a product owner can review |
| UI | Playwright + page objects | 26 per browser | Real user journeys: three users in three browser contexts |
| Accessibility | axe-core | 13 | WCAG 2.1 A/AA on every page, including error states |
| Keyword-driven | Robot Framework | 8 | Business-readable acceptance tests on the same framework |
| API collection | Postman + Newman | 15 requests, 39 assertions | Shareable smoke checks for manual testers and developers |
| Performance | Locust | 5 p95 thresholds + 0 errors | Latency and correctness under a realistic mix |

The pytest suite is 442 tests per browser run; with Chromium, Firefox and WebKit it is 522 test runs.

## Key techniques

* **Independent oracle.** EMI and schedules are checked against `framework/oracles.py`, which uses exact
  fractions (`fractions.Fraction`) instead of the app's `Decimal`. The oracle itself is verified against
  textbook values first (₹1,00,000 at 12% for 12 months = ₹8,884.88).
* **Boundary value analysis.** Every limit is tested at, just below and just above: amounts, tenures,
  income (₹24,999 vs ₹25,000), age on the server's date ("turns 21 tomorrow"), the 50% EMI rule
  (income one rupee either side of 2 x EMI), file size (exactly 2 MB vs 2 MB + 1 byte), credit score 649/650.
* **Model-based permission matrix.** A 10-line model of who may do what generates all
  3 roles x 4 actions x 6 statuses = 72 cases, and also checks that a refused action changes nothing.
* **Data independence.** Every test registers its own customer with unique data, so the suite runs in
  parallel (pytest-xdist) against one shared app, like a real shared environment.
* **No sleeps for synchronisation.** Asynchronous steps (the background credit check) are awaited by
  polling with a timeout (`framework/waits.py`); UI checks use Playwright's auto-retrying `expect`.
* **Black-box tests.** Tests never import the app. They use HTTP, SOAP, the browser and read-only SQL,
  so the same suite can run against any environment (`--base-url` or `TEST_ENV=staging`).
* **Mutation-style validation (bug hunt).** 15 realistic bugs can be switched on in the app. The suite
  must catch every one; see `bughunt/RESULTS.md`.

## Environments

| Environment | App | Database | How |
|---|---|---|---|
| Laptop | started by the test run on a free port | fresh SQLite per run | `pytest` |
| CI | started by the test run | PostgreSQL 16 service | GitHub Actions |
| Shared (example) | already running | optional, read-only | `TEST_ENV=staging` or `pytest --base-url ...` |

## Entry and exit criteria

* **Entry:** app builds and `/health` answers; seed data present.
* **Exit:** 100% of tests pass on Chromium, Firefox and WebKit; no WCAG A/AA violations; Locust thresholds
  met; every user story has at least one passing test (`reports/traceability.md`); bug hunt catches all bugs.

## Defect handling

Failures land in the Allure report with the masked HTTP exchange, SQL used, screenshots and a
Playwright trace. AssertionErrors are categorised as **product defects**; other errors as **test or
environment problems**, so triage starts in the right place. See `docs/bug-reports/` for examples of
how a defect found by this suite is written up.
