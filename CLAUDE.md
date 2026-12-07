# PayrollPilot

UAE payroll automation web app. Portfolio project, dummy data only.

## Stack
- Python + Flask, Jinja HTML templates, SQLite.
- No heavy frameworks.

## Design
"V3 accounting-software style". All colours and sizes are in `static/style.css`; no inline styles.
- Dark sidebar (`#1E2433`, 220px): Overview / Payroll / Accounting.
- Top bar 52px: company and month on the left; search, AI status, user on the right.
- Font: Inter only. Primary blue `#2563EB`. Radius 6px. Spacing 4/8/12/16/24.
- Status: coloured dot + text (Blocked / Review / Ready).
- Shared pieces (cards, status, table toolbar and footer) are in `templates/_ui.html`;
  table behaviour is in `static/ui.js`.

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
