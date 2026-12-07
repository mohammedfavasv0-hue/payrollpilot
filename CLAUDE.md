# PayrollPilot

UAE payroll automation web app. Portfolio project, dummy data only.

## Stack
- Python + Flask, Jinja HTML templates, SQLite.
- No heavy frameworks.

## Design
- White sidebar: Overview / Payroll / Accounting.
- Top bar.
- Fonts: Plus Jakarta Sans (headings), Inter (body).
- Primary blue: `#1D4ED8`.
- Status chips: Blocked / Review / Ready.

## Modules (build in this order)
1. Employees master
2. Attendance / OT / leave input
3. Advances ledger
4. Payroll run (gross, OT, pro-rata, deductions, net)
5. Incentive engine (per-department schemes, flat or tiered slabs, cap, eligibility)
6. Payslips PDF + WPS-style file + payroll journal entry
7. Gratuity & final settlement (UAE: 21 days/yr for the first 5 years, 30 days/yr after, basic salary only, 2-year cap)
8. AI review (pre-payroll checks + plain-English explanations)

## Rules
- One small step at a time.
- Explain changes in simple words.
- Keep calculation logic in separate Python files, with tests.
- Money is in AED, rounded to 2 decimals.
