"""Configuration, channel registry, and .env management for Open MMM Planner."""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ENV_PATH = PROJECT_ROOT / ".env"
ENV_EXAMPLE_PATH = PROJECT_ROOT / ".env.example"
EVIDENCE_DIR = PROJECT_ROOT / "evidence" / "pages"

load_dotenv(ENV_PATH, override=False)


@dataclass(frozen=True)
class ChannelSpec:
    key: str
    spend_col: str
    label: str
    short_label: str
    category: str
    color: str
    default_min_ratio: float
    default_max_ratio: float


CHANNELS: list[ChannelSpec] = [
    ChannelSpec(
        key="meta_prospecting",
        spend_col="spend_meta_prospecting",
        label="Meta Prospecting",
        short_label="Meta Prosp.",
        category="Paid Social",
        color="#6366f1",
        default_min_ratio=0.5,
        default_max_ratio=2.0,
    ),
    ChannelSpec(
        key="meta_retargeting",
        spend_col="spend_meta_retargeting",
        label="Meta Retargeting",
        short_label="Meta Retarg.",
        category="Paid Social",
        color="#a855f7",
        default_min_ratio=0.4,
        default_max_ratio=1.6,
    ),
    ChannelSpec(
        key="tiktok",
        spend_col="spend_tiktok",
        label="TikTok Ads",
        short_label="TikTok",
        category="Paid Social",
        color="#ec4899",
        default_min_ratio=0.3,
        default_max_ratio=2.4,
    ),
    ChannelSpec(
        key="google_brand",
        spend_col="spend_google_brand",
        label="Google Brand Search",
        short_label="Google Brand",
        category="Paid Search",
        color="#10b981",
        default_min_ratio=0.5,
        default_max_ratio=1.5,
    ),
    ChannelSpec(
        key="google_nonbrand_pmax",
        spend_col="spend_google_nonbrand_pmax",
        label="Google Non-Brand / PMax",
        short_label="Google PMax",
        category="Paid Search",
        color="#3b82f6",
        default_min_ratio=0.4,
        default_max_ratio=2.2,
    ),
    ChannelSpec(
        key="youtube",
        spend_col="spend_youtube",
        label="YouTube",
        short_label="YouTube",
        category="Upper Funnel",
        color="#f59e0b",
        default_min_ratio=0.2,
        default_max_ratio=2.5,
    ),
    ChannelSpec(
        key="email_sms",
        spend_col="spend_email_sms",
        label="Email & SMS",
        short_label="Email/SMS",
        category="Owned Retention",
        color="#06b6d4",
        default_min_ratio=0.6,
        default_max_ratio=1.6,
    ),
]

CHANNEL_MAP: dict[str, ChannelSpec] = {c.key: c for c in CHANNELS}

MANAGED_ENV_KEYS: list[dict[str, Any]] = [
    {
        "key": "BRAND_NAME",
        "group": "general",
        "label": "Brand Name",
        "secret": False,
        "placeholder": "AuraGlow Jewelry",
        "help": "Displayed in dashboards and Evidence Markdown exports.",
    },
    {
        "key": "DEFAULT_CONTRIBUTION_MARGIN",
        "group": "general",
        "label": "Default Contribution Margin",
        "secret": False,
        "placeholder": "0.68",
        "help": "Gross margin net of variable fulfillment/payment fees (0.10 to 0.95).",
    },
    {
        "key": "DATABASE_URL",
        "group": "database",
        "label": "Database URL",
        "secret": True,
        "placeholder": "sqlite:///./data/mmm.db",
        "help": "SQLite by default; swap to Neon/Supabase/Railway Postgres URL when scaling.",
    },
    {
        "key": "SHOPIFY_STORE_DOMAIN",
        "group": "shopify",
        "label": "Shopify Store Domain",
        "secret": False,
        "placeholder": "your-brand.myshopify.com",
        "help": "Your .myshopify.com domain without https://.",
    },
    {
        "key": "SHOPIFY_ACCESS_TOKEN",
        "group": "shopify",
        "label": "Shopify Admin Access Token",
        "secret": True,
        "placeholder": "shpat_...",
        "help": "Shopify Admin -> Settings -> Apps -> Develop apps -> read_orders scope.",
    },
    {
        "key": "META_AD_ACCOUNT_ID",
        "group": "meta_ads",
        "label": "Meta Ad Account ID",
        "secret": False,
        "placeholder": "act_1234567890",
        "help": "Found in Meta Ads Manager URL or Business Settings -> Ad Accounts.",
    },
    {
        "key": "META_ACCESS_TOKEN",
        "group": "meta_ads",
        "label": "Meta Marketing API Token",
        "secret": True,
        "placeholder": "EAA...",
        "help": "Business Suite -> System Users -> Generate Token with ads_read permission.",
    },
    {
        "key": "META_RETARGETING_CAMPAIGN_PATTERN",
        "group": "meta_ads",
        "label": "Meta Retargeting Regex",
        "secret": False,
        "placeholder": "retarget|rmkt|dpa|bof",
        "help": "Case-insensitive regex to split Meta spend into Retargeting vs Prospecting.",
    },
    {
        "key": "GOOGLE_ADS_CUSTOMER_ID",
        "group": "google_ads",
        "label": "Google Ads Customer ID",
        "secret": False,
        "placeholder": "123-456-7890",
        "help": "10-digit Google Ads account ID from top-right of Google Ads UI.",
    },
    {
        "key": "GOOGLE_ADS_DEVELOPER_TOKEN",
        "group": "google_ads",
        "label": "Google Ads Developer Token",
        "secret": True,
        "placeholder": "dev-token...",
        "help": "Google Ads -> Tools & Settings -> API Center.",
    },
    {
        "key": "GOOGLE_ADS_CLIENT_ID",
        "group": "google_ads",
        "label": "Google OAuth Client ID",
        "secret": False,
        "placeholder": "12345.apps.googleusercontent.com",
        "help": "Google Cloud Console -> APIs & Services -> Credentials.",
    },
    {
        "key": "GOOGLE_ADS_CLIENT_SECRET",
        "group": "google_ads",
        "label": "Google OAuth Client Secret",
        "secret": True,
        "placeholder": "GOCSPX-...",
        "help": "OAuth2 Client Secret paired with the Client ID above.",
    },
    {
        "key": "GOOGLE_ADS_REFRESH_TOKEN",
        "group": "google_ads",
        "label": "Google OAuth Refresh Token",
        "secret": True,
        "placeholder": "1//0...",
        "help": "Long-lived refresh token authorized for Google Ads API scope.",
    },
    {
        "key": "GOOGLE_BRAND_CAMPAIGN_PATTERN",
        "group": "google_ads",
        "label": "Google Brand Campaign Regex",
        "secret": False,
        "placeholder": "brand|branded",
        "help": "Splits Google Search spend into Brand vs Non-Brand/PMax.",
    },
    {
        "key": "TIKTOK_ADVERTISER_ID",
        "group": "tiktok_ads",
        "label": "TikTok Advertiser ID",
        "secret": False,
        "placeholder": "7123456789012345678",
        "help": "TikTok Ads Manager -> Account Info -> Advertiser ID.",
    },
    {
        "key": "TIKTOK_ACCESS_TOKEN",
        "group": "tiktok_ads",
        "label": "TikTok Marketing API Token",
        "secret": True,
        "placeholder": "act...",
        "help": "TikTok For Business Developer Portal -> Marketing API long-lived token.",
    },
    {
        "key": "KLAVIYO_API_KEY",
        "group": "klaviyo",
        "label": "Klaviyo Private API Key",
        "secret": True,
        "placeholder": "pk_...",
        "help": "Klaviyo -> Settings -> API Keys -> Create Private API Key (read metrics/campaigns).",
    },
]

SECRET_KEYS = {item["key"] for item in MANAGED_ENV_KEYS if item["secret"]}
ALLOWED_ENV_KEYS = {item["key"] for item in MANAGED_ENV_KEYS}


def get_env(key: str, default: str = "") -> str:
    """Read env value prioritizing process env then .env file."""
    val = os.getenv(key)
    if val is not None and val != "":
        return val
    if ENV_PATH.exists():
        file_vals = dotenv_values(ENV_PATH)
        fval = file_vals.get(key)
        if fval:
            return str(fval)
    return default


def get_port() -> int:
    try:
        return int(get_env("PORT", "8108"))
    except ValueError:
        return 8108


def get_database_url() -> str:
    return get_env("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'mmm.db').as_posix()}")


def get_brand_name() -> str:
    return get_env("BRAND_NAME", "AuraGlow Jewelry")


def get_default_margin() -> float:
    try:
        margin = float(get_env("DEFAULT_CONTRIBUTION_MARGIN", "0.68"))
        return min(max(margin, 0.1), 0.95)
    except ValueError:
        return 0.68


def mask_value(value: str, is_secret: bool) -> str:
    if not value:
        return ""
    if not is_secret:
        return value
    if len(value) <= 6:
        return "••••••"
    return f"{value[:3]}••••••{value[-4:]}"


def get_masked_settings() -> list[dict[str, Any]]:
    rows = []
    for item in MANAGED_ENV_KEYS:
        raw = get_env(item["key"], "")
        rows.append(
            {
                **item,
                "configured": bool(raw.strip()),
                "masked_value": mask_value(raw.strip(), item["secret"]),
            }
        )
    return rows


def validate_env_updates(updates: dict[str, str]) -> dict[str, str]:
    """Validate and sanitize managed .env updates, raising ValueError on invalid values."""
    cleaned: dict[str, str] = {}
    for k, v in updates.items():
        if k not in ALLOWED_ENV_KEYS:
            continue
        if not isinstance(v, str):
            raise ValueError(f"Setting '{k}' must be a string.")
        if "\n" in v or "\r" in v:
            raise ValueError(f"Setting '{k}' cannot contain newline characters.")
        val = v.strip()
        # Ignore unchanged masked placeholders sent back by the UI
        if "••••••" in val:
            continue

        if k == "DEFAULT_CONTRIBUTION_MARGIN" and val:
            try:
                margin = float(val)
            except ValueError as exc:
                raise ValueError("DEFAULT_CONTRIBUTION_MARGIN must be a number between 0.10 and 0.95.") from exc
            if not (0.10 <= margin <= 0.95):
                raise ValueError("DEFAULT_CONTRIBUTION_MARGIN must be between 0.10 and 0.95.")

        if k in ("META_RETARGETING_CAMPAIGN_PATTERN", "GOOGLE_BRAND_CAMPAIGN_PATTERN") and val:
            try:
                re.compile(val)
            except re.error as exc:
                raise ValueError(f"Invalid regular expression for {k}: {exc}") from exc

        if k == "DATABASE_URL" and val:
            if not (val.startswith("sqlite:///") or val.startswith("postgresql://") or val.startswith("postgres://")):
                raise ValueError(
                    "DATABASE_URL must start with 'sqlite:///', 'postgresql://', or 'postgres://'."
                )
            if val.startswith(("postgresql://", "postgres://")) and importlib.util.find_spec("psycopg") is None:
                raise ValueError(
                    "Postgres DATABASE_URL requires the optional `postgres` extra "
                    "(`uv pip install -e '.[postgres]'`)."
                )

        if k == "BRAND_NAME" and len(val) > 120:
            raise ValueError("BRAND_NAME must be 120 characters or fewer.")

        cleaned[k] = val
    return cleaned


def save_env_settings(updates: dict[str, str]) -> dict[str, Any]:
    """Persist allowed keys into local .env and update os.environ."""
    cleaned = validate_env_updates(updates)

    if not ENV_PATH.exists() and ENV_EXAMPLE_PATH.exists():
        ENV_PATH.write_text(ENV_EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    existing_lines: list[str] = []
    if ENV_PATH.exists():
        existing_lines = ENV_PATH.read_text(encoding="utf-8").splitlines()

    seen: set[str] = set()
    new_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in cleaned:
                new_lines.append(f"{key}={cleaned[key]}")
                seen.add(key)
                continue
        new_lines.append(line)

    for key, val in cleaned.items():
        if key not in seen:
            new_lines.append(f"{key}={val}")

    ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    for key, val in cleaned.items():
        if val:
            os.environ[key] = val
        else:
            os.environ.pop(key, None)

    return {"updated_keys": sorted(cleaned.keys()), "count": len(cleaned)}


def has_live_connector_keys() -> bool:
    shopify_ok = bool(get_env("SHOPIFY_STORE_DOMAIN") and get_env("SHOPIFY_ACCESS_TOKEN"))
    any_ad_ok = any(
        [
            bool(get_env("META_ACCESS_TOKEN") and get_env("META_AD_ACCOUNT_ID")),
            bool(get_env("GOOGLE_ADS_DEVELOPER_TOKEN") and get_env("GOOGLE_ADS_CUSTOMER_ID")),
            bool(get_env("TIKTOK_ACCESS_TOKEN") and get_env("TIKTOK_ADVERTISER_ID")),
        ]
    )
    return shopify_ok and any_ad_ok


def get_integrations_status() -> list[dict[str, Any]]:
    shopify_ready = bool(get_env("SHOPIFY_STORE_DOMAIN") and get_env("SHOPIFY_ACCESS_TOKEN"))
    meta_ready = bool(get_env("META_ACCESS_TOKEN") and get_env("META_AD_ACCOUNT_ID"))
    google_ready = bool(
        get_env("GOOGLE_ADS_DEVELOPER_TOKEN")
        and get_env("GOOGLE_ADS_CUSTOMER_ID")
        and get_env("GOOGLE_ADS_REFRESH_TOKEN")
    )
    tiktok_ready = bool(get_env("TIKTOK_ACCESS_TOKEN") and get_env("TIKTOK_ADVERTISER_ID"))
    klaviyo_ready = bool(get_env("KLAVIYO_API_KEY"))

    db_url = get_database_url()
    db_backend = "postgres" if db_url.startswith("postgres") else "sqlite"

    pymc_installed = importlib.util.find_spec("pymc_marketing") is not None
    meridian_installed = importlib.util.find_spec("meridian") is not None
    dlt_installed = importlib.util.find_spec("dlt") is not None
    robyn_r_bin = get_env("ROBYN_R_BIN", "Rscript")
    robyn_r_available = shutil.which(robyn_r_bin) is not None

    return [
        {
            "id": "shopify",
            "name": "Shopify Admin API",
            "category": "Data Source",
            "configured": shopify_ready,
            "status": "connected" if shopify_ready else "demo_fallback",
            "detail": "Pulls daily gross & new-customer revenue via dlt pipeline."
            if shopify_ready
            else "Set SHOPIFY_STORE_DOMAIN & SHOPIFY_ACCESS_TOKEN to sync live revenue.",
            "docs_hint": "Shopify Admin -> Settings -> Apps and sales channels -> Develop apps (read_orders).",
        },
        {
            "id": "meta_ads",
            "name": "Meta Ads (Prospecting + Retargeting)",
            "category": "Data Source",
            "configured": meta_ready,
            "status": "connected" if meta_ready else "demo_fallback",
            "detail": "Pulls campaign-level spend split by retargeting regex."
            if meta_ready
            else "Set META_AD_ACCOUNT_ID & META_ACCESS_TOKEN (ads_read).",
            "docs_hint": "Meta Business Settings -> System Users -> Generate Token with ads_read.",
        },
        {
            "id": "google_ads",
            "name": "Google Ads (Brand, Non-Brand/PMax, YouTube)",
            "category": "Data Source",
            "configured": google_ready,
            "status": "connected" if google_ready else "demo_fallback",
            "detail": "Pulls Search, PMax, and YouTube campaign daily spend."
            if google_ready
            else "Set GOOGLE_ADS_CUSTOMER_ID, DEVELOPER_TOKEN, and OAuth refresh token.",
            "docs_hint": "Google Ads -> Tools -> API Center + Google Cloud OAuth2 credentials.",
        },
        {
            "id": "tiktok_ads",
            "name": "TikTok Marketing API",
            "category": "Data Source",
            "configured": tiktok_ready,
            "status": "connected" if tiktok_ready else "demo_fallback",
            "detail": "Pulls daily TikTok ad account spend."
            if tiktok_ready
            else "Set TIKTOK_ADVERTISER_ID & TIKTOK_ACCESS_TOKEN.",
            "docs_hint": "TikTok For Business Developer Portal -> Marketing API.",
        },
        {
            "id": "klaviyo",
            "name": "Klaviyo (Email & SMS Volume)",
            "category": "Data Source",
            "configured": klaviyo_ready,
            "status": "connected" if klaviyo_ready else "optional",
            "detail": "Pulls campaign send counts & SMS costs."
            if klaviyo_ready
            else "Optional: set KLAVIYO_API_KEY to track email/SMS campaign sends.",
            "docs_hint": "Klaviyo -> Settings -> API Keys -> Private API Key (read-only).",
        },
        {
            "id": "database",
            "name": f"Warehouse ({db_backend.upper()})",
            "category": "Storage",
            "configured": True,
            "status": "ready",
            "detail": "Local SQLite under ./data/mmm.db (swap DATABASE_URL for Neon/Postgres)."
            if db_backend == "sqlite"
            else "Configured with external Postgres DATABASE_URL.",
            "docs_hint": "Set DATABASE_URL in .env to switch from local SQLite to Postgres.",
        },
        {
            "id": "builtin_mmm",
            "name": "Built-in Bayesian-Flavored MMM",
            "category": "Model Engine",
            "configured": True,
            "status": "ready",
            "detail": "Fast NumPy/SciPy geometric adstock + Hill saturation + bootstrap credible intervals.",
            "docs_hint": "Included in default install; runs in seconds.",
        },
        {
            "id": "pymc_marketing",
            "name": "PyMC-Marketing (pymc-labs/pymc-marketing)",
            "category": "Model Engine",
            "configured": pymc_installed,
            "status": "ready" if pymc_installed else "optional_extra",
            "detail": "Full MCMC Bayesian MMM with lift-test calibration priors."
            if pymc_installed
            else "Optional extra: install with `uv pip install -e '.[pymc]'`.",
            "docs_hint": "Apache-2.0 — https://github.com/pymc-labs/pymc-marketing",
        },
        {
            "id": "google_meridian",
            "name": "Google Meridian (google/meridian)",
            "category": "Model Engine",
            "configured": meridian_installed,
            "status": "ready" if meridian_installed else "optional_extra",
            "detail": "Google's Bayesian MMM & reach/frequency response curves."
            if meridian_installed
            else "Optional extra: install with `uv pip install -e '.[meridian]'`.",
            "docs_hint": "Apache-2.0 — https://github.com/google/meridian",
        },
        {
            "id": "meta_robyn",
            "name": "Meta Robyn R Script (facebookexperimental/Robyn)",
            "category": "Model Engine",
            "configured": robyn_r_available,
            "status": "ready" if robyn_r_available else "template_ready",
            "detail": "Rscript detected; run scripts/run_robyn.R for automated Nevergrad cross-check."
            if robyn_r_available
            else "R template ready at scripts/run_robyn.R (install R + Robyn package to run).",
            "docs_hint": "MIT — https://github.com/facebookexperimental/Robyn",
        },
        {
            "id": "dlt_hub",
            "name": "dlt Warehouse Loader (dlt-hub/dlt)",
            "category": "Pipeline",
            "configured": dlt_installed,
            "status": "ready" if dlt_installed else "optional_extra",
            "detail": "dlt installed; pipelines/dlt_warehouse.py ready for scheduled daily sync."
            if dlt_installed
            else "Optional extra: install with `uv pip install -e '.[dlt]'` (direct httpx sync works too).",
            "docs_hint": "Apache-2.0 — https://github.com/dlt-hub/dlt",
        },
        {
            "id": "evidence_dev",
            "name": "Evidence.dev Static Pages (evidence-dev/evidence)",
            "category": "Reporting",
            "configured": True,
            "status": "ready",
            "detail": "Exports static SQL-backed Markdown reports to ./evidence/pages/*.md.",
            "docs_hint": "MIT — https://github.com/evidence-dev/evidence",
        },
    ]
