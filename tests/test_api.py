"""
Test suite for the Invoice PDF API.

Each test gets its own throwaway SQLite file, so tests never touch your
real invoice database.
"""
import threading
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import app.config as config
from app.database import db
from app.pdf import compute_totals, format_money, generate_pdf
from main import app


SAMPLE_INVOICE = {
    "client": {"name": "Sarl Dupont", "email": "billing@example.com"},
    "items": [
        {"description": "Tour package", "quantity": 2, "unit_price": 100.0, "vat_rate": 20},
        {"description": "Insurance", "quantity": 1, "unit_price": 50.0, "vat_rate": 0},
    ],
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """TestClient wired to an isolated database with API key auth disabled."""
    db_path = str(tmp_path / "test_invoices.db")
    monkeypatch.setattr(config.settings, "sqlite_path", db_path)
    monkeypatch.setattr(config.settings, "api_key", "")
    monkeypatch.setattr(db, "path", db_path)
    db._local = threading.local()  # drop connections opened against the old file
    db.init_db()

    with TestClient(app) as test_client:
        yield test_client

    db.close()
    db._local = threading.local()


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------

def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["invoices"] == 0
    assert body["version"]


def test_root_lists_entry_points(client):
    body = client.get("/").json()
    assert body["docs"] == "/docs"
    assert body["invoices"] == "/invoices"


# ---------------------------------------------------------------------------
# Creating invoices
# ---------------------------------------------------------------------------

def test_create_invoice_computes_totals(client):
    response = client.post("/invoices", json=SAMPLE_INVOICE)
    assert response.status_code == 201, response.text
    body = response.json()

    # 2 * 100 * 1.20 + 1 * 50 = 290.00
    assert body["totals"]["subtotal"] == 250.0
    assert body["totals"]["vat_total"] == 40.0
    assert body["totals"]["total"] == 290.0
    assert body["number"].startswith("INV-")
    assert body["pdf_url"] == f"/invoices/{body['id']}/pdf"
    assert len(body["items"]) == 2
    assert body["items"][0]["line_total"] == 200.0
    assert body["items"][0]["vat_amount"] == 40.0


def test_create_receipt_and_quote_types(client):
    for doc_type in ("receipt", "quote"):
        payload = {**SAMPLE_INVOICE, "type": doc_type, "number": f"TEST-{doc_type.upper()}"}
        response = client.post("/invoices", json=payload)
        assert response.status_code == 201, response.text
        assert response.json()["type"] == doc_type


def test_duplicate_number_rejected(client):
    payload = {**SAMPLE_INVOICE, "number": "INV-DUP-1"}
    assert client.post("/invoices", json=payload).status_code == 201
    assert client.post("/invoices", json=payload).status_code == 409


def test_items_are_required(client):
    response = client.post("/invoices", json={"client": {"name": "X"}, "items": []})
    assert response.status_code == 422


def test_blank_client_name_rejected(client):
    response = client.post(
        "/invoices", json={"client": {"name": "   "}, "items": SAMPLE_INVOICE["items"]}
    )
    assert response.status_code == 422


def test_due_date_before_issue_date_rejected(client):
    issue = date.today()
    payload = {
        **SAMPLE_INVOICE,
        "issue_date": issue.isoformat(),
        "due_date": (issue - timedelta(days=1)).isoformat(),
    }
    response = client.post("/invoices", json=payload)
    assert response.status_code == 422


def test_bad_currency_rejected(client):
    response = client.post("/invoices", json={**SAMPLE_INVOICE, "currency": "EU"})
    assert response.status_code == 422


def test_due_date_defaults_from_settings(client):
    payload = {**SAMPLE_INVOICE, "issue_date": date.today().isoformat()}
    body = client.post("/invoices", json=payload).json()
    expected = (date.today() + timedelta(days=config.settings.default_due_days)).isoformat()
    assert body["due_date"] == expected


# ---------------------------------------------------------------------------
# Reading & filtering
# ---------------------------------------------------------------------------

def test_list_then_get_by_number(client):
    created = client.post("/invoices", json={**SAMPLE_INVOICE, "number": "INV-LOOKUP"}).json()

    listing = client.get("/invoices").json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == created["id"]

    fetched = client.get("/invoices/by-number/INV-LOOKUP").json()
    assert fetched["client_name"] == "Sarl Dupont"
    assert len(fetched["items"]) == 2


def test_list_filters_by_status_and_client(client):
    client.post("/invoices", json={**SAMPLE_INVOICE, "status": "paid", "number": "INV-A"})
    client.post(
        "/invoices",
        json={**SAMPLE_INVOICE, "status": "draft", "number": "INV-B",
              "client": {"name": "Claire Martin"}},
    )

    assert client.get("/invoices", params={"status": "paid"}).json()["total"] == 1
    assert client.get("/invoices", params={"client": "claire"}).json()["total"] == 1
    assert client.get("/invoices", params={"client": "nobody"}).json()["total"] == 0


def test_get_missing_invoice_returns_404(client):
    assert client.get("/invoices/999").status_code == 404
    assert client.get("/invoices/by-number/NOPE").status_code == 404
    assert client.get("/invoices/999/pdf").status_code == 404


# ---------------------------------------------------------------------------
# PDF rendering
# ---------------------------------------------------------------------------

def test_pdf_download_is_a_real_pdf(client):
    created = client.post("/invoices", json=SAMPLE_INVOICE).json()
    response = client.get(f"/invoices/{created['id']}/pdf")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert 'filename="INV-' in response.headers["content-disposition"]
    assert response.content[:5] == b"%PDF-"
    assert len(response.content) > 1000


def test_pdf_handles_french_characters_and_multiline_address(client):
    payload = {
        **SAMPLE_INVOICE,
        "client": {
            "name": "Caf\u00e9 \u00c9l\u00e8ve & Fils",
            "address": "12 rue de la R\u00e9publique\n69002 Lyon",
        },
        "notes": "Merci ! Total = 290 \u20ac",
    }
    created = client.post("/invoices", json=payload).json()
    response = client.get(f"/invoices/{created['id']}/pdf")
    assert response.status_code == 200
    assert response.content[:5] == b"%PDF-"


def test_generate_pdf_directly_returns_bytes():
    invoice = {
        "number": "INV-UNIT-1",
        "type": "invoice",
        "status": "draft",
        "currency": "EUR",
        "issue_date": "2026-01-15",
        "due_date": "2026-02-14",
        "company_name": "Unit Test Co",
        "client_name": "Someone",
        "items": [
            {"position": 1, "description": "Thing", "quantity": 3, "unit_price": 10.0, "vat_rate": 20}
        ],
        "totals": {"subtotal": 30.0, "vat_total": 6.0, "total": 36.0},
        "notes": "note",
        "payment_terms": "30 days",
    }
    data = generate_pdf(invoice)
    assert isinstance(data, bytes)
    assert data[:5] == b"%PDF-"


def test_compute_totals_and_money_formatting():
    items = [
        {"quantity": 2, "unit_price": 100.0, "vat_rate": 20},
        {"quantity": 1, "unit_price": 50.0, "vat_rate": 0},
    ]
    totals = compute_totals(items)
    assert totals == {"subtotal": 250.0, "vat_total": 40.0, "total": 290.0}
    assert format_money(1234.5, "EUR") == "1,234.50\u00a0\u20ac"
    assert format_money(10, "USD") == "10.00\u00a0$"


# ---------------------------------------------------------------------------
# Status / delete
# ---------------------------------------------------------------------------

def test_status_update_and_delete(client):
    created = client.post("/invoices", json=SAMPLE_INVOICE).json()

    updated = client.patch(
        f"/invoices/{created['id']}/status", json={"status": "paid"}
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "paid"

    assert client.patch("/invoices/999/status", json={"status": "paid"}).status_code == 404

    assert client.delete(f"/invoices/{created['id']}").status_code == 204
    assert client.get(f"/invoices/{created['id']}").status_code == 404
    assert client.delete(f"/invoices/{created['id']}").status_code == 404


def test_invalid_status_rejected(client):
    created = client.post("/invoices", json=SAMPLE_INVOICE).json()
    response = client.patch(f"/invoices/{created['id']}/status", json={"status": "nope"})
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Booking integration
# ---------------------------------------------------------------------------

def test_invoice_from_booking(client):
    payload = {
        "booking_reference": "MT-2026-0042",
        "client": {"name": "Claire Martin", "email": "claire@example.com"},
        "lines": [
            {"label": "Atlas Morocco tour", "amount": 1200.0, "vat_rate": 20},
            {"label": "Motorcycle rental", "amount": 450.0, "vat_rate": 20},
            {"label": "Travel insurance", "amount": 49.0, "vat_rate": 0},
        ],
    }
    body = client.post("/invoices/from-booking", json=payload).json()

    assert body["number"] == "MT-2026-0042"
    assert body["status"] == "sent"
    assert body["totals"]["subtotal"] == 1699.0
    assert body["totals"]["vat_total"] == 330.0
    assert body["totals"]["total"] == 2029.0
    assert "MT-2026-0042" in body["notes"]

    assert client.get(f"/invoices/{body['id']}/pdf").content[:5] == b"%PDF-"


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

def test_api_key_required_when_configured(client, monkeypatch):
    monkeypatch.setattr(config.settings, "api_key", "super-secret")

    assert client.get("/invoices").status_code == 401
    assert client.get("/invoices", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/invoices", headers={"X-API-Key": "super-secret"}).status_code == 200

    # Health stays open so uptime monitors can probe it
    assert client.get("/health").status_code == 200
