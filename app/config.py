"""
Configuration management for the Invoice PDF API
"""
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional
import os


class Settings(BaseSettings):
    """API configuration settings"""

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )

    # ============================================================
    # SQLite Database Settings
    # ============================================================
    sqlite_path: str = os.getenv("SQLITE_PATH", "./invoices.db")

    # ============================================================
    # API Settings
    # ============================================================
    api_title: str = "Invoice PDF API"
    api_version: str = "1.0.0"
    api_description: str = "FastAPI service that generates branded PDF invoices, receipts and quotes"

    # Server settings
    host: str = os.getenv("API_HOST", os.getenv("HOST", "0.0.0.0"))
    port: int = int(os.getenv("API_PORT", os.getenv("PORT", "8000")))
    reload: bool = os.getenv("API_RELOAD", os.getenv("RELOAD", "false")).lower() == "true"

    # ============================================================
    # CORS Settings
    # ============================================================
    cors_origins_raw: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost,http://127.0.0.1,http://localhost:5500,"
        "http://localhost:3000,http://localhost:8000"
    )
    cors_allow_origin_regex: Optional[str] = os.getenv(
        "CORS_ALLOW_ORIGIN_REGEX",
        r"^https://[a-z0-9-]+\.trycloudflare\.com$"
    )
    cors_allow_credentials: bool = True
    cors_allow_methods: List[str] = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    cors_allow_headers: List[str] = ["*"]

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.cors_origins_raw.split(",") if o.strip()]

    # ============================================================
    # Authentication Settings
    # ============================================================
    # When empty, the API is open (development mode).
    # Set API_KEY in .env to require an X-API-Key header on every call.
    api_key: str = os.getenv("API_KEY", "")

    # ============================================================
    # Default company identity (used when an invoice has no `company`)
    # ============================================================
    company_name: str = os.getenv("COMPANY_NAME", "My Company")
    company_address: str = os.getenv("COMPANY_ADDRESS", "")
    company_email: str = os.getenv("COMPANY_EMAIL", "")
    company_tax_id: str = os.getenv("COMPANY_TAX_ID", "")

    # ============================================================
    # Document branding
    # ============================================================
    brand_color: str = os.getenv("BRAND_COLOR", "#1e3a5f")
    brand_color_light: str = os.getenv("BRAND_COLOR_LIGHT", "#eef3f9")
    accent_color: str = os.getenv("ACCENT_COLOR", "#0ea5e9")
    default_currency: str = os.getenv("DEFAULT_CURRENCY", "EUR")
    default_due_days: int = int(os.getenv("DEFAULT_DUE_DAYS", "30"))

    # ============================================================
    # Invoice numbering
    # ============================================================
    number_prefix: str = os.getenv("NUMBER_PREFIX", "INV")
    number_year: bool = os.getenv("NUMBER_YEAR", "true").lower() == "true"

    # ============================================================
    # Pagination
    # ============================================================
    default_page_size: int = 50
    max_page_size: int = 1000


settings = Settings()
