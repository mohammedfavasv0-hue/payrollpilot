# PayrollPilot

**AI-assisted UAE payroll: from attendance to WPS file, payslips, gratuity and journal entries.**

A Python / Flask / SQLite web app built as a portfolio project. All data is made up.

## The problem

Monthly payroll in a small UAE company often runs on spreadsheets, where these go wrong:

1. **Messy attendance:** days, leave and overtime arrive late and in different formats.
2. **Overtime errors:** normal and night / rest day rates get mixed up.
3. **Pro-rata mistakes:** joiners and leavers are over- or under-paid.
4. **Lost advances:** loan instalments are forgotten or deducted twice.
5. **Incentive slabs:** each department has its own rules, hard to apply by hand.
6. **Unnoticed salary typos:** 8,000 becomes 80,000.
7. **WPS rejections:** missing or badly formed IBANs and person IDs.
8. **Ghost or duplicate payments:** pay with no work, or two people on one bank account.
9. **Gratuity miscalculation:** the 21 / 30 day rule and the cap are easy to get wrong.
10. **Late final settlements:** the 14-day deadline is missed.
11. **Manual journals:** payroll and gratuity are re-typed into the accounts, or never provided for.
12. **Hard to explain:** employees and owners ask why pay changed, and the answer takes hours.

## What it does

| Module | What it does |
|---|---|
| Employees | Employee master with salary parts, bank details and IBAN format check |
| Attendance & OT | Monthly days, leave and overtime, typed in or uploaded from Excel |
| Advances & Loans | Ledger with automatic instalments and running balances |
| Payroll Run | Gross, overtime, pro-rata, deductions and net, with checks, approval lock and Excel register |
| Incentives | Per-department schemes with flat or tiered slabs, caps and eligibility rules |
| Payslips, WPS, Journal | Payslip PDFs, a WPS-style salary file (demo format) and balanced journal entries |
| Gratuity & Settlement | Gratuity, final settlement with due date, and monthly provision |
| AI review | Pre-payroll checks, plain-English explanations, questions and an owner's summary |

## AI review

Plain Python code runs the checks. A **Blocker** stops approval; a **Review** asks for a look.

| Blocker | Review |
|---|---|
| Basic salary changed by more than 30% | Net pay above 2x the 6-month average |
| Missing or badly formed IBAN | Department cost up more than 20% |
| Same IBAN on two employees | Overtime above the limit |
| Full salary with no days worked and no paid leave | No attendance, pro-rata or unpaid leave |
| Negative net pay | Incentive scheme not approved |

The AI (Claude) then explains each issue, explains a payslip against last month, answers
questions about the month, and writes the owner's summary.

**Golden rule: the AI explains. It never changes numbers, and nothing changes without a human.**

- Every figure comes from the calculation code. The AI's answer is only shown as text.
- A suggested fix comes from the checks, needs a confirm click and is written to an audit log.
- IBANs, WPS IDs and full names are removed from what is sent to the AI.
- AI wording is not automatically verified, so the figures on screen remain the record.

## Accounting

- **Payroll accrual:** salary, overtime and incentive expense by department (cost centre),
  against employee advances and salaries payable. A payment entry follows when marked paid.
- **Gratuity provision:** the monthly movement in the end of service liability, by department.
  A final settlement releases the provision held and expenses any difference.
- **CSV export:** each entry downloads in a manual journal import layout for Zoho Books.
  It has not yet been tested against a live Zoho Books account.

## Screenshots

### Dashboard
![Dashboard](docs/screenshots/dashboard.png)

### Payroll run
![Payroll run](docs/screenshots/payroll-run.png)

### Incentives
![Incentives](docs/screenshots/incentives.png)

### Gratuity and final settlement
![Gratuity](docs/screenshots/gratuity.png)

### Payslip
![Payslip](docs/screenshots/payslip.png)

### WPS salary file
![WPS file](docs/screenshots/wps.png)

## How to run (Windows)

You need Python 3.11 or later. In PowerShell, inside the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe seed.py
.\.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5000 and pick **November 2026**. This is a local development server,
with no login; do not put it on the internet.

The demo data has deliberate mistakes to find, including a salary typo and bad IBANs.
To start again, use **Settings → Reset demo data** or `seed.py --reset`.

### Offline mode (no API key)

No key is needed. The top bar shows **AI: offline mode**, explanations come from templates,
and the question box answers simple questions only.

To turn the AI on, copy `.env.example` to `.env`, add your Anthropic API key and restart.
`.env` is ignored by git. API calls are billed to your key.

## Tested

99 automated tests. The AI is mocked, so tests make no API calls.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

Cases worked out by hand and checked by the tests:

| Case | Expected (AED) |
|---|---|
| 3 days unpaid leave on a 7,000 salary | deduct 700.00, net 6,300.00 |
| Joined 18 November, 5,500 salary, 13 days | 2,383.33 |
| 62 normal overtime hours on 2,800 basic | 904.17 |
| Sales commission, 560,000 against a 500,000 target | 8,400.00 flat, 1,900.00 tiered |
| Gratuity, 2 years on 8,000 basic | 11,200.00 |
| Gratuity, 3 years on 5,000 basic | 10,500.00 |
| Gratuity, 7 years on 6,000 basic | 33,000.00 |
| Gratuity, 6 years 4 months on 8,000 basic | 38,666.67 |
| Final settlement for the same employee (leave added, advance taken off) | 40,866.67 |

## Important

Demo data only. The payroll, overtime, gratuity and settlement rules are simplified and
must be confirmed by HR and legal advisers before any real use. The WPS file is a demo
format and is not for submission to a bank.
