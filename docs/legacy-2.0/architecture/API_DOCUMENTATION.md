# API Documentation

Interactive OpenAPI documentation is available at `/docs` when the API is running.

| Verb | Path | Input | Output |
|---|---|---|---|
| GET | `/health` | — | service status |
| GET | `/api/financials/summary` | — | totals, variance, record/dept counts |
| GET | `/api/financials/variance` | — | department budget/actual/variance rows |
| GET | `/api/financials/anomalies` | — | rule-triggered department/category rows |
| GET | `/api/forecast` | periods 1–24; metric actual/budget | historical totals and projections |
| POST | `/api/scenario` | `{ "cost_change_pct": 5, "revenue": 1000, "revenue_change_pct": 2 }` | adjusted cost/revenue/net |
| POST | `/api/ingest` | multipart `file` | validation and ingestion result |
| GET | `/api/documents/search` | q query string | retrieved text and source metadata |
| POST | `/api/chat` | `{ "question": "..." }` | answer, intent, source labels and analysis |
| GET | `/api/reports/excel` | — | Excel workbook attachment |

Upload limit is 15 MiB. Financial files require department, category, period, budget and actual columns. Allowed extensions are CSV, XLSX, PDF, TXT and MD.
