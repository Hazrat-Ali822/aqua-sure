# AQUA SURE User Acceptance Test Checklist

Run these checks on the test site, PythonAnywhere. Use made-up data only. Each person tests with their own account and role, so the permissions are tested too.

Record the result of every step:

- **Pass:** it behaved as expected.
- **Fail:** note what happened. Take a screenshot if you can, and send it to the developer.

AT numbers refer to SRS section 10.

## 0. Preparation (owner)

1. Create one account per role in **Users and settings**, each with a strong password:
   - Owner
   - Storekeeper
   - Production Supervisor
   - Purchasing Officer
   - Sales Officer
   - Salesman
   - Accountant
   - HR / Payroll Officer
   - Auditor
2. In **Employees**, link the salesman's employee record to the salesman's account.
3. Set up the master data:
   - units, a product with a 19-litre returnable size, and its container type
   - a retail price
   - a main warehouse, a damaged-stock location, and a vehicle with its stock location
   - two customers, one with a credit limit and one with a limit of 0
   - a supplier and two raw materials

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 0.1 | Sign in with a wrong password 5 times as the salesman | The account is locked for 15 minutes; the audit log shows the failures | |
| 0.2 | As the salesman, open `/app/accounting/journals/` | "Permission denied" page | |

## 1. Purchase to stock (purchasing officer, owner, storekeeper)

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 1.1 | Create a purchase order for 1,000 caps; the owner approves it | The order is approved and locked | |
| 1.2 | Storekeeper receives 600 accepted and 40 rejected (AT-01) | Stock rises by 600 only; the order shows "partially received" | |
| 1.3 | Accountant opens **Supplier payments**, then **Supplier balances** | The supplier is owed the value of the 600 accepted | |
| 1.4 | Accountant pays part of it from the bank | The supplier balance falls by the payment | |

## 2. Production (production supervisor, owner)

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 2.1 | Create and approve a recipe; plan a batch of 200 | The batch shows the planned materials | |
| 2.2 | Complete it with 195 accepted and 5 rejected (AT-02) | Materials leave stock; 195 bottles enter finished goods | |

## 3. Counter sales and receipts (sales officer, accountant)

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 3.1 | Counter sale of 10 bottles, customer pays part in cash | The invoice shows the balance due; the customer holds 10 bottles | |
| 3.2 | Sell to the cash-only customer without payment | Blocked by the credit limit | |
| 3.3 | Try to sell more than is in stock (AT-03) | Blocked with a clear message | |
| 3.4 | Record a receipt against the invoice (AT-05) | The invoice balance falls; any extra stays as customer credit | |
| 3.5 | Return 2 bottles, one of them damaged | The credit is applied; good stock goes back, damaged stock goes to the damaged location | |

## 4. Route day (storekeeper, salesman, accountant)

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 4.1 | Create a load and issue 100 bottles (AT-13) | Main stock falls by 100, the van rises by 100 | |
| 4.2 | Salesman accepts the load on a phone | The load is "on route" | |
| 4.3 | Salesman records 3 drops, one of them a spot sale, with cash and empties (AT-14, AT-18) | An invoice for each drop; customer bottle holdings change | |
| 4.4 | Try to open a second load for the same salesman (AT-19) | Refused | |
| 4.5 | Accountant records a 500 fuel expense paid from this load's cash and approves it | The expense is approved | |
| 4.6 | Check-in with counts that do not add up (AT-16) | Refused, with the difference explained | |
| 4.7 | Check-in with correct counts, including 2 short | 2 bottles are charged to the salesman | |
| 4.8 | Settle cash, handing over 100 less than expected (AT-17) | Expected cash = cash collected − 500 fuel; a cash shortage of 100 is recorded | |

## 5. Accounting (accountant, owner, auditor)

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 5.1 | Open **Reconciliation** | "All accounts reconcile" | |
| 5.2 | Post a manual journal that does not balance (AT-09) | Refused | |
| 5.3 | Post a balanced manual journal, then reverse it (AT-10) | The reversal links to the original; the original cannot be edited | |
| 5.4 | Open profit and loss for this month (AT-11) | Net sales and cost agree with **Reports → Sales and gross margin** for the same dates | |
| 5.5 | Open the balance sheet | Assets equal liabilities plus equity | |
| 5.6 | Close last month; try to post something dated last month | Refused; only the owner can reopen the month | |

## 6. Payroll and commission (HR, owner, accountant, salesman)

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 6.1 | HR adds salary structure lines for two employees | Shown in **Salary structures** | |
| 6.2 | HR creates a 2% commission plan, assigns it to the salesman, and calculates commission for the period (AT-08) | Each line shows the invoice, rule, basis, rate and amount | |
| 6.3 | Owner approves the commission; HR prepares payroll | The salesman's payroll includes the commission | |
| 6.4 | HR recovers the salesman's shortages in the payroll | Net pay falls by the recovery | |
| 6.5 | Owner approves the payroll; accountant pays it; try to pay it again | Paid once; the second attempt is refused | |
| 6.6 | Sign in as the salesman, then open **Commission** | Only the salesman's own commission is visible | |

## 7. Reports and audit (owner, auditor)

| # | Check | Expected result | Result |
| --- | --- | --- | --- |
| 7.1 | Open every report under **Reports** and download one as CSV | Pages open; the CSV opens in a spreadsheet | |
| 7.2 | **Receivables ageing** total | Equals accounts receivable in the trial balance | |
| 7.3 | Open the audit log; filter by user and date; open an edit event | The event shows the old and new values | |

## Sign-off

The software is accepted for production when every step passes or has an agreed fix.

| Role | Name | Date | Signature |
| --- | --- | --- | --- |
| Owner | | | |
| Accountant | | | |
