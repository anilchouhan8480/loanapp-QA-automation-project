# User stories

The requirements LoanPath is tested against. Every automated test links to one or more stories with
`@pytest.mark.story("US-NN")`; each run writes `reports/traceability.md` (story → tests → results).

| ID | Story | Key acceptance criteria |
|---|---|---|
| US-01 | Register as a customer | Unique email (case-insensitive); password 8–64 chars with upper, lower and digit; real date of birth; optional 10-digit mobile starting 6–9 |
| US-02 | Sign in and out | Bearer token for the API, HttpOnly cookie for pages; same error for unknown email and wrong password; 5 failures lock the account for 15 minutes |
| US-03 | Get an EMI quote | Reducing-balance EMI rounded half-up to the paisa; product limits are inclusive; totals equal the real repayment schedule |
| US-04 | Save and change a draft application | Product limits, valid individual PAN (4th character P), reference `LP-YYYY-NNNNNN`, only drafts can change, money stored as integer paise |
| US-05 | Upload KYC documents | PDF, PNG or JPEG judged by content (not file name); 1 byte to 2 MB inclusive; only while the application is a draft |
| US-06 | Submit an eligible application | PAN card required; age 21–60 on the server's date; minimum income ₹25,000 salaried / ₹40,000 self-employed; EMI at most half of income; all failed rules reported together |
| US-07 | Automatic credit check | Runs in the background after submit; score from the SOAP credit bureau; below 650 is auto-rejected, otherwise the application goes under review |
| US-08 | Loan officer review | Officer recommends or rejects applications under review; rejection needs a reason of at least 5 characters |
| US-09 | Manager approval (maker-checker) | Only a branch manager approves, and only after an officer's recommendation; wrong role → 403, wrong status → 409 |
| US-10 | Repayment schedule | Created on approval: one installment per month of tenure, principal adds up to the loan, last balance is zero |
| US-11 | Cancel an application | Customer can cancel a draft, submitted or under-review application; never after a decision |
| US-12 | Status notifications | Customer is notified of the credit check result, recommendation, approval and rejection |
| US-13 | Audit trail | Every change is recorded in order, with the actor, the status change and any remarks |
| US-14 | Manager dashboard and export | KPIs (applications, approvals, rejections, approval rate, approved amount) match the data; CSV export matches the data |
| US-15 | Privacy of applications | Customers never see other customers' applications, documents, schedules or notifications; staff don't see drafts |
| US-16 | Accessible pages | Every page passes axe-core WCAG 2.1 A/AA checks; all form fields have labels |
