# Invoice PDF API

[![CI](https://github.com/Fararouille/invoice-pdf-api/actions/workflows/ci.yml/badge.svg)](https://github.com/Fararouille/invoice-pdf-api/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A self-hosted FastAPI service that turns structured data into **branded PDF invoices, receipts and quotes**.

Pure Python end to end — ReportLab renders the PDF, so there is nothing to install system-wide (no wkhtmltopdf, no WeasyPrint/Pango, no Chrome). It runs the same on Windows, Linux and macOS.

Built to pair with your booking widgets: POST a completed booking and get back an invoice with a downloadable PDF.

## Features

- **Three document types** — `invoice`, `receipt`, `quote`, each with its own closing text
- **Automatic sequential numbering** — `INV-2026-0001`, `INV-2026-0002`, ... (prefix and year are configurable)
- **Correct money maths** — per-line totals, VAT grouped by rate, subtotal / VAT / amount due
- **Customisable branding** — company block, brand colour, currency, due-date terms via `.env`
- **Booking → invoice in one call** — wire the mototour / tour-booking widgets straight to billing
- **Optional API key auth** — set `API_KEY` to require an `X-API-Key` header on every request
- **21 automated tests** + GitHub Actions CI across Ubuntu/Windows and Python 3.11/3.12

## Quick Start

```bash
git clone https://github.com/Fararouille/invoice-pdf-api.git
cd invoice-pdf-api
run.bat          # Windows — creates the venv, installs deps, seeds demo data, starts the server
```

Or manually:

```bash
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux / macOS
pip install -r requirements.txt
python seed_demo.py          # optional: 3 sample documents
python main.py
```

The API starts at **http://localhost:8000** — interactive docs at **http://localhost:8000/docs**.

## API Endpoints

### Public
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Liveness probe (stays open even when API key auth is on) |
| GET | `/` | Service info and entry points |

### Documents (require `X-API-Key` when `API_KEY` is set)
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/invoices` | List, filter by `status` or `client`, paginate with `limit`/`offset` |
| POST | `/invoices` | Create an invoice, receipt or quote → `201` |
| GET | `/invoices/{id}` | Full document with line items and totals |
| GET | `/invoices/by-number/{number}` | Look up by number (e.g. `INV-2026-0001`) |
| GET | `/invoices/{id}/pdf` | **Download the rendered PDF** |
| PATCH | `/invoices/{id}/status` | Change status: `draft` → `sent` → `paid` |
| DELETE | `/invoices/{id}` | Remove a document and its line items |
| POST | `/invoices/from-booking` | Build an invoice from a booking payload |

## Examples

### Create an invoice

```bash
curl -X POST http://localhost:8000/invoices \
  -H "Content-Type: application/json" \
  -d '{
    "type": "invoice",
    "currency": "EUR",
    "company": {
      "name": "Mototour SARL",
      "address": "14 Avenue des Motards\n69003 Lyon, France",
      "email": "billing@mototour.example",
      "tax_id": "FR12 345 678 901"
    },
    "client": {
      "name": "Sarl Dupont Voyages",
      "address": "8 Rue de la Republique\n75002 Paris, France",
      "email": "compta@dupont-voyages.example"
    },
    "items": [
      { "description": "Alps Adventure tour - 7 days", "quantity": 2, "unit_price": 899.0, "vat_rate": 20 },
      { "description": "Travel insurance",             "quantity": 2, "unit_price": 49.0,  "vat_rate": 0  }
    ],
    "notes": "All motorcycles are insured.",
    "payment_terms": "Payment due within 30 days by bank transfer."
  }'
```

Response includes the computed totals and a ready-to-use PDF link:

```json
{
  "id": 4,
  "number": "INV-2026-0004",
  "totals": { "subtotal": 1896.0, "vat_total": 359.6, "total": 2255.6 },
  "pdf_url": "/invoices/4/pdf"
}
```

### Download the PDF

```bash
curl -OJ http://localhost:8000/invoices/4/pdf
# -> INV-2026-0004.pdf
```

### Turn a booking into an invoice

This is the integration point for your booking widgets:

```bash
curl -X POST http://localhost:8000/invoices/from-booking \
  -H "Content-Type: application/json" \
  -d '{
    "booking_reference": "MT-2026-0042",
    "client": { "name": "Claire Martin", "email": "claire@example.com" },
    "lines": [
      { "label": "Atlas Morocco tour",  "amount": 1200.0, "vat_rate": 20 },
      { "label": "Motorcycle rental",   "amount": 450.0,  "vat_rate": 20 },
      { "label": "Travel insurance",    "amount": 49.0,   "vat_rate": 0  }
    ]
  }'
```

The booking reference becomes the invoice number, and the invoice is created already marked `sent`.

## Configuration (`.env`)

Copy `.env.example` to `.env` and edit:

```
SQLITE_PATH=./invoices.db     # SQLite file location
API_HOST=0.0.0.0
API_PORT=8000
CORS_ORIGINS=...              # Comma-separated allowed origins

API_KEY=                      # Empty = open (dev). Set a long random string to lock it down.

COMPANY_NAME=My Company       # Defaults used when a request has no "company" block
COMPANY_ADDRESS=...
COMPANY_EMAIL=...
COMPANY_TAX_ID=...

BRAND_COLOR=#1e3a5f           # Header band and headings
BRAND_COLOR_LIGHT=#eef3f9     # Meta strip background
DEFAULT_CURRENCY=EUR
DEFAULT_DUE_DAYS=30           # Auto due date for invoices

NUMBER_PREFIX=INV             # INV-2026-0001
NUMBER_YEAR=true
```

> **IMPORTANT:** never commit `.env`. It is already covered by `.gitignore`, and only `.env.example` (with placeholders) is tracked.

### Enabling auth

```bash
# .env
API_KEY=some-long-random-string
```

```bash
curl -H "X-API-Key: some-long-random-string" http://localhost:8000/invoices
```

Without the header you get `401`. `/health` stays open for uptime monitors.

## Testing

```bash
pytest
```

```
21 passed
```

Each test gets its own throwaway SQLite file, so the suite never touches your real invoice database.

CI runs on every push: **Ubuntu + Windows × Python 3.11 + 3.12**, then boots the live server and downloads a real PDF to prove the whole stack works.

## Project Structure

```
invoice-pdf-api/
├── main.py                  # FastAPI app entry + /health
├── seed_demo.py             # 3 sample documents
├── run.bat                  # One-click start (Windows)
├── requirements.txt
├── pytest.ini
├── .env.example
├── app/
│   ├── config.py            # Settings (pydantic-settings)
│   ├── database.py          # SQLite layer + schema
│   ├── models.py            # Pydantic request/response models
│   ├── pdf.py               # ReportLab document rendering
│   ├── auth.py              # Optional API key dependency
│   └── routes/
│       └── invoices.py      # CRUD + PDF download
├── tests/
│   └── test_api.py          # 21 tests
└── .github/workflows/ci.yml # GitHub Actions
```

## Use with the Mototour / Tour Booking widgets

When a customer completes a booking in the widget, POST the booking summary to `/invoices/from-booking` from your FastAPI backend and return `pdf_url` to the customer, or attach it to a confirmation email.

The same API also works for the `Gestion-des-notes-de-frais` project — send each expense line as an item and receive a formatted receipt.

## License

MIT © Youssef Elgharib
