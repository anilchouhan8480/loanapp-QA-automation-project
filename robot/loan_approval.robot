*** Settings ***
Documentation       Keyword-driven acceptance tests for LoanPath, in business language.
...                 Keywords come from LoanPathLibrary.py, which reuses the pytest framework's
...                 API client, test data factories and independent EMI oracle.
Library             LoanPathLibrary.py
Suite Setup         Start LoanPath If Needed
Suite Teardown      Stop LoanPath


*** Test Cases ***
EMI Quotes Match The Reference Table
    [Tags]    US-03    smoke
    EMI For PERSONAL Loan Of 250000 Over 24 Months Should Be 11944.25
    EMI For VEHICLE Loan Of 800000 Over 60 Months Should Be 16703.92
    EMI For EDUCATION Loan Of 1000000 Over 120 Months Should Be 13493.50

Customer Gets A Loan Approved By Two People
    [Documentation]    Maker-checker: an officer recommends, a manager approves.
    [Tags]    US-08    US-09    US-10    smoke
    Given A Registered Customer Aged 32
    When The Customer Applies For A PERSONAL Loan Of 300000 Over 36 Months
    And The Customer Uploads A PAN Card And Submits
    Then The Application Status Becomes UNDER_REVIEW
    When The Loan Officer Recommends The Application
    And The Branch Manager Approves The Application
    Then The Application Status Should Be APPROVED
    And The Repayment Schedule Should Have 36 Installments And End At Zero
    And The Customer Should See Status Approved In The Browser

Low Credit Score Is Rejected Automatically
    [Tags]    US-07
    Given A Registered Customer Aged 45
    When The Customer Applies For A PERSONAL Loan Of 100000 Over 12 Months With Credit Score 649
    And The Customer Uploads A PAN Card And Submits
    Then The Application Status Becomes REJECTED

A Loan Officer Cannot Give Final Approval
    [Tags]    US-09
    Given A Registered Customer Aged 28
    When The Customer Applies For A VEHICLE Loan Of 600000 Over 48 Months
    And The Customer Uploads A PAN Card And Submits
    Then The Application Status Becomes UNDER_REVIEW
    When The Loan Officer Recommends The Application
    And The Loan Officer Tries To Approve The Application
    Then The Request Should Be Refused With HTTP 403
    And The Application Status Should Be PENDING_APPROVAL

Turns 21 Tomorrow Is Too Young
    [Tags]    US-06
    [Template]    Age Boundary
    20    tomorrow     AGE_OUT_OF_RANGE

Turned 21 Today Is Old Enough
    [Tags]    US-06
    [Template]    Age Boundary
    21    in a year    ACCEPTED

Turns 61 Tomorrow Is Still Eligible
    [Tags]    US-06
    [Template]    Age Boundary
    60    tomorrow     ACCEPTED

Turned 61 Today Is Too Old
    [Tags]    US-06
    [Template]    Age Boundary
    61    in a year    AGE_OUT_OF_RANGE


*** Keywords ***
Age Boundary
    [Documentation]    Data-driven check of the 21 to 60 age rule, on the server's date.
    [Arguments]    ${age}    ${next_birthday}    ${expected}
    A Customer Whose Age Is ${age} With Next Birthday ${next_birthday}
    The Customer Applies For A PERSONAL Loan Of 50000 Over 12 Months
    The Customer Uploads A PAN Card And Submits
    IF    '${expected}' == 'ACCEPTED'
        The Submission Should Be Accepted
    ELSE
        The Submission Should Be Refused Because ${expected}
    END
