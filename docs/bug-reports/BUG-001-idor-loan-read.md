# BUG-001: Customer can read another customer's loan application (IDOR)

| Field | Value |
|---|---|
| Severity | Critical (personal and financial data of every customer is exposed) |
| Priority | P1, fix before release |
| Found by | 7 tests: `test_customer_cannot_read_another_customers_loan` (all 5 cases), `test_loan_ids_are_not_enumerable` (both in `tests/security/test_access_control.py`) and the UI test `test_customer_cannot_open_someone_elses_loan` |
| Component | Shared loan-read access check: `GET /api/loans/{id}`, `/status`, `/schedule`, `/history`, `/documents/{id}` and the page `/loans/{id}` |
| Environment | LoanPath 1.0.0, API and Chromium |
| How it was found | Bug hunt, flag `idor_loan_read` (an injected defect, used to prove the suite catches this class of bug) |

## Steps to reproduce

1. Register customer A and create a draft application. Note its id, e.g. `42`.
2. Register customer B and sign in as B.
3. `GET /api/loans/42` with B's token.

## Expected

`404 Not Found`, with no hint that application 42 exists (US-15).

## Actual

`200 OK` with A's full application: name, PAN, income, amount, EMI and the list of documents. The same
happens on every read endpoint (status, schedule, history, document download) and on the loan page.

## Evidence

* Allure: the failing tests with the masked request/response pairs attached, plus a screenshot of B's
  browser showing A's loan page.
* Write actions on A's loan (cancel, approve) were still refused (`test_customer_cannot_act_on_another_customers_loan`
  passed), which narrows the fault to the shared *read* check.

## Notes for the fix

Ownership must be checked in the shared `get_loan` service for reads exactly as it is for writes. The
suite checks the API, the page and neighbouring ids, so a fix that only hides the data in the UI would
still fail.
