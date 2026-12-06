# BUG-002: EMI is rounded down to the whole rupee

| Field | Value |
|---|---|
| Severity | High (every customer is quoted and scheduled with the wrong installment) |
| Priority | P1 |
| Found by | 53 tests: 40 EMI API tests (reference table and oracle), 4 schedule tests, 2 draft tests, 1 eligibility test, 1 database test and 5 UI tests (calculator, live EMI preview on the apply form, schedule page) |
| Component | EMI calculation (`/api/emi`, applications, repayment schedule) |
| How it was found | Bug hunt, flag `emi_rounding` (injected defect) |

## Steps to reproduce

1. `GET /api/emi?product=PERSONAL&amount=250000&tenure_months=24`

## Expected

`emi = 11944.25` (reducing-balance formula, rounded half-up to the paisa; independently confirmed by
exact fraction arithmetic in `framework/oracles.py`).

## Actual

`emi = 11944.00`. The difference is small per month but systematic: the missing paise pile up in
the last installment, so the customer's final payment is wrong and statements don't reconcile.

## Why the tests caught it

The suite never compares money as floats and never re-uses the app's own code as the expected
value. The oracle is exact (`fractions.Fraction`) and is itself verified against textbook values
before it is trusted.
