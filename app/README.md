# LoanPath (system under test)

A small lending web app built to be tested by the LoanPath QA framework in the parent folder.
It's a realistic target: role-based access, a maker-checker workflow, money calculations,
file uploads, a background job, a SOAP integration and a manager dashboard.

## Run it

```powershell
pip install -e ./app
python -m loanpath --port 8000
```

Open http://127.0.0.1:8000. API docs are at http://127.0.0.1:8000/docs.

The first start creates `loanpath.db` (SQLite) with demo data:

| Role | Email | Password |
|---|---|---|
| Customer | rahul.verma@example.com | Customer@123 |
| Loan officer | officer@loanpath.test | Officer@123 |
| Branch manager | manager@loanpath.test | Manager@123 |

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `LOANPATH_DATABASE_URL` | `sqlite:///./loanpath.db` | Any SQLAlchemy URL. CI uses `postgresql+psycopg://...` |
| `LOANPATH_SECRET_KEY` | dev-only value | Signs session tokens. Always set it outside your laptop. |
| `LOANPATH_CREDIT_CHECK_DELAY` | `1.5` | Seconds before the background credit check runs |
| `LOANPATH_TOKEN_MINUTES` | `60` | Session lifetime |
| `LOANPATH_PASSWORD_ITERATIONS` | `600000` | PBKDF2 rounds. Test runs lower it to keep logins fast. |
| `LOANPATH_BUGS` | empty | Comma-separated bug flags for the bug hunt (see `loanpath/bugs.py`) |

## Business rules

| Product | Amount (₹) | Tenure (months) | Rate |
|---|---|---|---|
| Personal | 10,000 to 5,00,000 | 6 to 60 | 13.50% |
| Vehicle | 50,000 to 15,00,000 | 12 to 84 | 9.25% |
| Education | 25,000 to 10,00,000 | 12 to 120 | 10.50% |

* EMI = P·r·(1+r)^n / ((1+r)^n − 1), rounded half-up to the paisa. Money is stored as integer paise.
* Eligibility at submit: age 21 to 60; income at least ₹25,000 (salaried) or ₹40,000 (self-employed);
  EMI at most 50% of income. A PAN card document is required.
* PAN must match `AAAAA9999A` and belong to an individual (4th character `P`).
* The mock bureau's score is `300 + (PAN digits mod 601)`; below 650 is auto-rejected.

Workflow: `DRAFT → SUBMITTED → (credit check) → UNDER_REVIEW → PENDING_APPROVAL → APPROVED`,
with `REJECTED` and `CANCELLED` branches. Officers recommend or reject; only managers approve.
A role that may never do an action gets 403; a valid role in the wrong status gets 409.
