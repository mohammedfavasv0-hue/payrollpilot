# PayrollPilot – AI-assisted UAE payroll

A payroll automation web app for UAE companies. Portfolio project using dummy data only.

## Problems it solves
- Messy attendance data
- Overtime errors
- Pro-rata mistakes
- WPS file rejections
- Gratuity miscalculation
- Late final settlements
- Department incentive slabs that are hard to apply
- Unnoticed salary typos

## Status
In development.

## AI review (optional)
The app works without any API key ("AI: offline mode" uses template text).
To turn the AI on, create a file named `.env` in this folder with:

    ANTHROPIC_API_KEY=your-key-here

Then restart the app. `.env` is ignored by git. The AI only writes text: all figures
come from the calculation code. IBANs, WPS IDs and full names are not sent.
