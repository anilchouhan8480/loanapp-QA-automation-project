# BUG-003: Loan officer can give the final approval (maker-checker bypass)

| Field | Value |
|---|---|
| Severity | Critical (one person can approve a loan alone; breaks a mandatory banking control) |
| Priority | P1 |
| Found by | 8 tests: 5 cases of the permission matrix (`tests/api/test_workflow.py::test_permission_matrix[officer-approve-*]`), `test_loan_officer_cannot_give_final_approval`, the BDD scenario "A loan officer cannot give the final approval" and the UI test `test_loan_officer_gets_no_approve_button` |
| Component | Workflow rules (`POST /api/loans/{id}/approve`) |
| How it was found | Bug hunt, flag `officer_can_approve` (injected defect) |

## Steps to reproduce

1. As a customer, submit an eligible application; wait for the credit check (status `UNDER_REVIEW`).
2. As the loan officer, recommend it (status `PENDING_APPROVAL`).
3. As the same loan officer, `POST /api/loans/{id}/approve`.

## Expected

`403 Forbidden`. Only a branch manager may approve, and only after an officer's recommendation (US-09).

## Actual

`200 OK`, status `APPROVED`, `decided_by` is the officer who also recommended it.

## Why the tests caught it

The permission matrix is generated from a small model of the rules (role x action x status), so the
"wrong role" cases are tested as thoroughly as the happy path, at API, UI and BDD level. It also caught a
side effect a happy-path test would miss: in 4 of the 5 failing matrix cases the officer still could not
approve, but now got `409 Conflict` instead of `403 Forbidden`, because the rules suddenly treated
"approve" as something an officer may do.
