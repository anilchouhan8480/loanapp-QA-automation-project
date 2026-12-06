Feature: Maker-checker approval
  Two different people must agree before money is lent:
  a loan officer recommends, then a branch manager approves.

  Background:
    Given a customer aged 35
    And a personal loan draft of 300000 rupees over 36 months
    And the customer is SALARIED with a monthly income of 90000 rupees
    And the customer has submitted the application with a PAN card
    And the credit check has passed

  @US-08 @US-09 @US-10
  Scenario: An officer recommends and a manager approves
    When the loan officer recommends the application
    And the branch manager approves the application
    Then the application status is APPROVED
    And the customer has a repayment schedule of 36 monthly installments

  @US-09
  Scenario: A loan officer cannot give the final approval
    Given the loan officer has recommended the application
    When the loan officer tries to approve the application
    Then the request is refused with HTTP 403
    And the application status is PENDING_APPROVAL

  @US-09
  Scenario: A manager cannot skip the officer's review
    When the branch manager tries to approve the application
    Then the request is refused with HTTP 409
    And the application status is UNDER_REVIEW

  @US-08 @US-13
  Scenario: A rejection must give a reason, and the reason is recorded
    When the loan officer rejects the application saying "Salary credits do not match the payslips"
    Then the application status is REJECTED
    And the audit trail ends with REJECTED by the loan officer saying "Salary credits do not match the payslips"
