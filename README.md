# LoanPath QA

[![CI](https://github.com/anilchouhan8480/loanpath-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/anilchouhan8480/loanpath-qa/actions/workflows/ci.yml)
[![Allure report](https://img.shields.io/badge/Allure-live%20report-orange)](https://anilchouhan8480.github.io/loanpath-qa/)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Playwright](https://img.shields.io/badge/Playwright-Chromium%20%7C%20Firefox%20%7C%20WebKit-2EAD33)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

A complete **test automation framework in Python (Pytest + Playwright)** for **LoanPath**, a small but
realistic lending web app built for this project: customers apply for loans, a background credit check
calls a SOAP credit bureau, a loan officer recommends, a branch manager approves (maker-checker), and
approval creates an EMI repayment schedule.

The framework tests it at every layer (API, database, SOAP, security, OpenAPI contract, BDD, UI on three
browsers, accessibility, keyword-driven, Postman and load) and proves its own value with a **bug hunt**:
15 realistic bugs can be switched on in the app, and the suite has to catch them.

## Results at a glance

**Bug hunt: 15 of 15 injected bugs caught.** 102 different tests caught at least one of them, and
every catch was confirmed by re-running the test with the bug switched off. [Full results](bughunt/RESULTS.md)

| Measure | Result |
|---|---|
| Pytest tests | **442 per browser**, 522 test runs across Chromium, Firefox and WebKit |
| Full run on a laptop, all 3 browsers | all green: 68 s in parallel + 45 s for the serial tests |
| Same suite on PostgreSQL 16 | all green (CI runs it on every push) |
| Contract fuzzing | 24 OpenAPI operations, up to 25 generated requests each, 0 server errors |
| Accessibility | 0 WCAG 2.1 A/AA violations on 13 pages and states, in all 3 browsers (axe-core) |
| Robot Framework | 8 keyword-driven acceptance tests |
| Postman / Newman | 15 requests, 39 assertions |
| Load (Locust, 20 users, 30 s) | 0 errors; p95 of the EMI API 7 ms (threshold 300 ms) |

Live Allure report (history, trends, screenshots, request logs): **https://anilchouhan8480.github.io/loanpath-qa/**

![Allure report: 522 tests, 100% passed](docs/images/allure-overview.png)

![Loan page with the repayment schedule](docs/images/loan-page.png)

## The bug hunt

A test suite is only worth something if it fails when the product is wrong. LoanPath has 15 realistic
bugs behind switches (`app/loanpath/bugs.py`); the tests never read them. `bughunt/run_bughunt.py` runs
the whole suite once with no bugs (must be green), then once per bug, and records which tests failed.

| Bug that was switched on | Caught by | Layers |
|---|---|---|
| EMI rounded down to the rupee instead of the paisa | 53 tests | API, UI, DB |
| Maximum tenure treated as exclusive (60 months refused) | 14 tests | API, UI |
| Age computed from the birth year only | 4 tests | API, BDD |
| Company PANs accepted for personal loans | 3 tests | API |
| Customer can read another customer's loan (IDOR) | 7 tests | Security, UI |
| Loan officer can give final approval | 8 tests | API, BDD, UI |
| Manager can approve without an officer's recommendation | 4 tests | API, BDD |
| Application can be submitted without a PAN card | 2 tests | API, UI |
| Repayment schedule one installment short | 51 tests | API, UI, BDD, DB |
| Dashboard's approved amount includes rejected loans | 3 tests | API |
| Review remarks rendered as raw HTML (stored XSS) | 2 tests | Security |
| Loan page stops polling, status never updates | 2 tests | UI |
| EMI API returns amounts as strings (contract break) | 16 tests | API, Contract |
| Income field on the apply form has no label | 3 tests | Accessibility, UI |
| Rejections not written to the audit trail | 4 tests | API, BDD, DB, Security |

The first run of the hunt found two bugs caught by only one test each, so I added a second, independent
check for both (a UI test and a server-side HTML check). Details: [bughunt/RESULTS.md](bughunt/RESULTS.md).

## What makes it more than a demo

* **An independent oracle for money.** EMI and repayment schedules are checked against exact fraction
  arithmetic (`fractions.Fraction`), not against the app's own code. The oracle is unit-tested against
  textbook values first (₹1,00,000 at 12% for 12 months = ₹8,884.88).
* **Boundary values everywhere.** "Turns 21 tomorrow" vs "turned 21 today" on the *server's* date; income
  ₹24,999 vs ₹25,000; EMI one rupee either side of half the income; exactly 2 MB vs 2 MB + 1 byte;
  credit score 649 vs 650.
* **A model-based permission matrix.** A 10-line model of the maker-checker rules generates all
  3 roles x 4 actions x 6 statuses = 72 cases, and checks that a refused action changes nothing.
* **Three users at once in the browser.** One UI test drives a customer, a loan officer and a branch
  manager in three separate browser contexts, signed in through the API (fast and stable).
* **Parallel and independent.** Every test creates its own data, so 8 workers share one app safely.
  Global numbers (dashboard KPIs) are tested serially against an independent SQL query.
* **Black box.** Tests never import the app: HTTP, SOAP, browser and read-only SQL only. The same suite
  runs against a shared environment with `--base-url https://...`.
* **Traceability.** `@pytest.mark.story("US-09")` links tests to [user stories](docs/user-stories.md);
  every run writes a story-by-story coverage report.
* **Honest reports.** Allure shows each HTTP exchange (passwords and tokens masked), SQL used, screenshots
  and Playwright traces on failure, and separates product defects from test problems.

## Architecture

```mermaid
flowchart LR
    subgraph T["tests/ (pytest)"]
        direction TB
        t1[unit] --- t2[api] --- t3[db] --- t4[soap] --- t5[security]
        t6[contract] --- t7[bdd] --- t8[ui] --- t9[a11y]
    end
    subgraph F["framework/"]
        direction TB
        f1[LoanPathApi + SOAP client] --- f2[page objects]
        f3[EMI oracle + factories] --- f4[workflows + waits]
        f5[plugins: server, browser,<br/>traceability, reporting]
    end
    subgraph A["app/ LoanPath (FastAPI)"]
        direction TB
        a1[REST API + web pages] --- a2[SOAP credit bureau]
        a3[(SQLite / PostgreSQL)]
    end
    T --> F --> A
    R[robot/ Robot Framework] --> F
    N[postman/ Newman] --> A
    L[perf/ Locust] --> A
```

## The system under test

| | |
|---|---|
| Roles | customer, loan officer, branch manager (demo accounts are seeded) |
| Products | personal 13.50%, vehicle 9.25%, education 10.50%, each with amount and tenure limits |
| Rules | age 21–60, minimum income by employment type, EMI at most half of income, individual PAN, PAN card upload |
| Workflow | draft → submitted → credit check → under review → pending approval → approved (or rejected / cancelled) |
| Integrations | SOAP 1.1 credit bureau with a WSDL; background job for the credit check |
| Security | JWT + HttpOnly cookie, login lockout, strict CSP, magic-byte upload checks, XXE-safe XML parsing |

Details: [app/README.md](app/README.md). Run it on its own with `python -m loanpath` and open http://127.0.0.1:8000.

## Run it

```powershell
git clone https://github.com/anilchouhan8480/loanpath-qa.git
cd loanpath-qa
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium firefox webkit

python scripts/run_suite.py                                   # everything, Chromium (starts the app for you)
python scripts/run_suite.py --browsers chromium firefox webkit
python scripts/run_suite.py --report                          # + Allure HTML report (needs Java and Node.js)

pytest -m "api and smoke"                                     # any slice, by marker
pytest tests/ui --headed --slowmo 300                         # watch the browser
pytest --base-url https://your-env.example                   # test an already-running instance
```

Other suites (start the app first with `python -m loanpath --port 8000`):

```powershell
robot --pythonpath . --outputdir reports/robot robot/
npx newman run postman/LoanPath.postman_collection.json -e postman/local.postman_environment.json
locust -f perf/locustfile.py --host http://127.0.0.1:8000 --headless -u 20 -r 5 -t 45s
python bughunt/run_bughunt.py                                 # the bug hunt (about 30 minutes)
```

## Project layout

```
app/                 LoanPath, the system under test (FastAPI, Jinja2, SQLAlchemy, lxml)
framework/
  api/               REST client (Allure logging, secret masking) and SOAP client (zeep)
  pages/             Page objects (role and label locators first, data-testid for the rest)
  data/              Test data factories (Faker en_IN) and in-memory sample files
  plugins/           pytest plugins: app bootstrap, browser sessions, traceability, reporting
  schemas/           JSON Schema contracts for every response
  oracles.py         Exact EMI and schedule oracle
  workflows.py       Put a loan into any state through the public API
tests/               unit, api, db, soap, security, contract, bdd, ui, a11y
robot/               Robot Framework suite + keyword library on top of the framework
postman/             Postman collection and environment (run with Newman)
perf/                Locust load test with pass/fail thresholds
bughunt/             Bug hunt runner and its results
docs/                Test strategy, test plan, user stories, example bug reports
.github/workflows/   CI: lint, API on PostgreSQL, UI on 3 browsers, extras, Allure to GitHub Pages
```

## CI pipeline

Every push runs five jobs: **lint + framework unit tests** → in parallel: **API/DB/SOAP/security/contract/BDD
against PostgreSQL 16**, **UI + accessibility on Chromium, Firefox and WebKit** (one job each), and
**Robot + Newman + Locust**. On `main`, the Allure results of all jobs are merged into one report with
history and published to GitHub Pages.

## Documentation

* [Test strategy](docs/test-strategy.md): risks, pyramid, techniques, environments, exit criteria
* [Test plan](docs/test-plan.md): scope and test design per user story
* [User stories](docs/user-stories.md): the requirements, with acceptance criteria
* [Bug hunt results](bughunt/RESULTS.md): which tests caught which injected bug
* [Example bug reports](docs/bug-reports/): how a defect found by the suite is written up

## License

MIT
