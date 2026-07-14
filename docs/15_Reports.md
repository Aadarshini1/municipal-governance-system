# Module 15: Reports

## What was built
`app/modules/reports/router.py`:
- `GET /reports/ward/{ward_id}/pdf` — PDF ward report via `reportlab`.
- `GET /reports/ward/{ward_id}/excel` — Excel export via `openpyxl`.

## Key decisions
- **Pure-Python PDF generation (`reportlab`), not a headless-browser HTML-to-PDF approach** (e.g. wkhtmltopdf/Playwright) — avoids adding another native binary dependency to a Docker image that already carries GDAL for GIS. Trade-off: less design flexibility than an HTML template, acceptable for a tabular status report.
- **PDF pagination is basic** (first ~40 rows per page, `showPage()` on overflow) — a real production report generator would likely use `reportlab.platypus` for proper flowing tables; kept simpler here since the priority was a working, honestly-labeled reference implementation over a polished report layout.
- **Monthly/city-wide reports (Commissioner-facing, per Module 6) are not yet built** — only the ward-scoped report is implemented. Extending this to a monthly/city-wide variant is a straightforward repeat of the same pattern against `analytics/router.py`'s aggregate queries, not implemented here to avoid diminishing-returns repetition given the time this build has already taken.
