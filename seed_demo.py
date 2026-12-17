"""
Seed the database with a few sample documents so /docs and the list endpoint
have something to show straight after a fresh install.

Usage:  python seed_demo.py
"""
from datetime import date, timedelta

from app.config import settings
from app.database import db

TODAY = date.today()

SAMPLES = [
    {
        "type": "invoice",
        "status": "sent",
        "currency": "EUR",
        "issue_date": TODAY - timedelta(days=3),
        "due_date": TODAY + timedelta(days=27),
        "company_name": "Mototour SARL",
        "company_address": "14 Avenue des Motards\n69003 Lyon, France",
        "company_email": "billing@mototour.example",
        "company_tax_id": "FR12 345 678 901",
        "client_name": "Sarl Dupont Voyages",
        "client_address": "8 Rue de la Republique\n75002 Paris, France",
        "client_email": "compta@dupont-voyages.example",
        "client_tax_id": "FR98 765 432 100",
        "notes": "Thank you for booking with us. All motorcycles are insured.",
        "payment_terms": "Payment due within 30 days by bank transfer.\nIBAN FR76 3000 6000 0112 3456 7890 189",
        "items": [
            {"description": "Alps Adventure tour - 7 days", "quantity": 2, "unit_price": 899.0, "vat_rate": 20},
            {"description": "BMW R1250GS rental - 7 days", "quantity": 2, "unit_price": 640.0, "vat_rate": 20},
            {"description": "Hotel half board - 6 nights", "quantity": 12, "unit_price": 85.0, "vat_rate": 10},
            {"description": "Travel insurance", "quantity": 2, "unit_price": 49.0, "vat_rate": 0},
        ],
    },
    {
        "type": "receipt",
        "status": "paid",
        "currency": "EUR",
        "issue_date": TODAY - timedelta(days=12),
        "due_date": TODAY - timedelta(days=12),
        "company_name": "Mototour SARL",
        "company_address": "14 Avenue des Motards\n69003 Lyon, France",
        "company_email": "billing@mototour.example",
        "client_name": "Claire Martin",
        "client_email": "claire.martin@example.com",
        "notes": "Payment received in full. This receipt confirms your booking.",
        "items": [
            {"description": "Atlas Morocco tour deposit", "quantity": 1, "unit_price": 350.0, "vat_rate": 20},
            {"description": "Optional luggage transfer", "quantity": 1, "unit_price": 45.0, "vat_rate": 20},
        ],
    },
    {
        "type": "quote",
        "status": "draft",
        "currency": "EUR",
        "issue_date": TODAY,
        "due_date": TODAY + timedelta(days=15),
        "company_name": "Mototour SARL",
        "company_address": "14 Avenue des Motards\n69003 Lyon, France",
        "company_email": "billing@mototour.example",
        "client_name": "Corporate Retreats GmbH",
        "client_address": "Hauptstrasse 5\n10115 Berlin, Germany",
        "client_email": "events@corporate-retreats.example",
        "notes": "Prices are valid for 15 days. Group discount already applied.",
        "items": [
            {"description": "Custom 5-day team tour", "quantity": 1, "unit_price": 4250.0, "vat_rate": 20},
            {"description": "Guide service - per day", "quantity": 5, "unit_price": 320.0, "vat_rate": 20},
            {"description": "Support vehicle", "quantity": 1, "unit_price": 780.0, "vat_rate": 20},
        ],
    },
]


def main() -> None:
    db.init_db()
    existing = db.count()
    if existing:
        print(f"Database already contains {existing} invoice(s) - skipping seed.")
        return

    for sample in SAMPLES:
        items = sample.pop("items")
        record = dict(sample)
        record["number"] = db.next_number()
        record["company_name"] = record.get("company_name") or settings.company_name
        created = db.create_invoice(record, items)
        print(f"  created {created['number']:<16} {created['type']:<8} "
              f"{created['client_name']:<28} {created['totals']['total']:>10.2f} {created['currency']}")

    print(f"\nSeeded {len(SAMPLES)} documents. Try:")
    print("  GET http://localhost:8000/invoices")
    print("  GET http://localhost:8000/invoices/1/pdf")


if __name__ == "__main__":
    main()
