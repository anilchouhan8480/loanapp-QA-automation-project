@US-06
Feature: Eligibility at submission
  A customer can only submit an application that meets LoanPath's lending rules.
  Each rule is checked on its exact boundary.

  Scenario Outline: The minimum income depends on the employment type
    Given a customer aged 30
    And a personal loan draft of 10000 rupees over 12 months
    And the customer is <employment> with a monthly income of <income> rupees
    When the customer submits the application
    Then the application is <outcome>

    Examples:
      | employment    | income | outcome                             |
      | SALARIED      | 24999  | refused because INCOME_BELOW_MINIMUM |
      | SALARIED      | 25000  | accepted                            |
      | SELF_EMPLOYED | 39999  | refused because INCOME_BELOW_MINIMUM |
      | SELF_EMPLOYED | 40000  | accepted                            |

  Scenario Outline: The applicant must be 21 to 60 years old
    Given a customer aged <age> whose next birthday is <next_birthday>
    And a personal loan draft of 10000 rupees over 12 months
    And the customer is SALARIED with a monthly income of 50000 rupees
    When the customer submits the application
    Then the application is <outcome>

    Examples:
      | age | next_birthday | outcome                         |
      | 20  | tomorrow      | refused because AGE_OUT_OF_RANGE |
      | 21  | in a year     | accepted                        |
      | 60  | tomorrow      | accepted                        |
      | 61  | in a year     | refused because AGE_OUT_OF_RANGE |
