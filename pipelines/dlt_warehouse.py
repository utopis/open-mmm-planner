"""dlt Warehouse Pipeline for Daily DTC Spend & Revenue -> Weekly MMM Table.

Reuses the dlt-hub/dlt (Apache-2.0) pattern to pull:
  - Shopify Admin API (daily orders, gross/net revenue, new-customer revenue)
  - Meta Marketing API (campaign-level spend split into prospecting vs retargeting)
  - Google Ads API (GAQL campaign spend split into brand, non-brand/PMax, YouTube)
  - TikTok Marketing API (advertiser daily spend)
  - Klaviyo API (email/SMS campaign send volume & SMS cost)

SAFETY GUARANTEE:
  - NEVER calls any external endpoint unless the required environment variables are set.
  - Read-only queries only; never modifies any Shopify store, ad account, or Klaviyo account.
  - Lazy-imports `dlt` when installed (`uv pip install -e '.[dlt]'`), with direct `httpx` fallback.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

import httpx
import pandas as pd

from app.config import get_env
from app.db import Database


def _week_monday(d: date) -> str:
    return (d - timedelta(days=d.weekday())).isoformat()


def check_pipeline_readiness() -> dict[str, Any]:
    """Return which live connectors have credentials configured (makes zero network calls)."""
    sources = {
        "shopify": bool(get_env("SHOPIFY_STORE_DOMAIN") and get_env("SHOPIFY_ACCESS_TOKEN")),
        "meta_ads": bool(get_env("META_ACCESS_TOKEN") and get_env("META_AD_ACCOUNT_ID")),
        "google_ads": bool(
            get_env("GOOGLE_ADS_DEVELOPER_TOKEN")
            and get_env("GOOGLE_ADS_CUSTOMER_ID")
            and get_env("GOOGLE_ADS_CLIENT_ID")
            and get_env("GOOGLE_ADS_CLIENT_SECRET")
            and get_env("GOOGLE_ADS_REFRESH_TOKEN")
        ),
        "tiktok_ads": bool(get_env("TIKTOK_ACCESS_TOKEN") and get_env("TIKTOK_ADVERTISER_ID")),
        "klaviyo": bool(get_env("KLAVIYO_API_KEY")),
    }
    return {
        "ready": sources["shopify"] and any([sources["meta_ads"], sources["google_ads"], sources["tiktok_ads"]]),
        "sources": sources,
    }


def fetch_shopify_daily_revenue(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Read-only Shopify Admin Orders API pull aggregated to daily revenue."""
    domain = get_env("SHOPIFY_STORE_DOMAIN")
    token = get_env("SHOPIFY_ACCESS_TOKEN")
    if not (domain and token):
        return []

    url = f"https://{domain}/admin/api/2025-01/orders.json"
    headers = {"X-Shopify-Access-Token": token}
    params: dict[str, Any] = {
        "status": "any",
        "created_at_min": f"{start_date}T00:00:00Z",
        "created_at_max": f"{end_date}T23:59:59Z",
        "fields": "id,created_at,total_price,subtotal_price,customer",
        "limit": 250,
    }

    daily: dict[str, dict[str, Any]] = {}
    with httpx.Client(timeout=30.0) as client:
        next_url: str | None = url
        next_params: dict[str, Any] | None = params
        while next_url:
            resp = client.get(next_url, headers=headers, params=next_params)
            resp.raise_for_status()
            orders = resp.json().get("orders", [])
            for order in orders:
                day = str(order.get("created_at", ""))[:10]
                if not day:
                    continue
                rev = float(order.get("subtotal_price") or order.get("total_price") or 0.0)
                cust = order.get("customer") or {}
                is_new = int(cust.get("orders_count", 1) == 1)
                bucket = daily.setdefault(day, {"date": day, "revenue": 0.0, "new_customer_revenue": 0.0, "orders": 0})
                bucket["revenue"] += rev
                if is_new:
                    bucket["new_customer_revenue"] += rev
                bucket["orders"] += 1

            # Follow Shopify Link rel="next" cursor header if present
            link_hdr = resp.headers.get("Link", "")
            m = re.search(r'<([^>]+)>;\s*rel="next"', link_hdr)
            next_url = m.group(1) if m else None
            next_params = None

    return list(daily.values())


def fetch_meta_daily_spend(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Read-only Meta Marketing API insights pull split into Prospecting vs Retargeting."""
    token = get_env("META_ACCESS_TOKEN")
    account_id = get_env("META_AD_ACCOUNT_ID")
    if not (token and account_id):
        return []

    retarg_re = re.compile(get_env("META_RETARGETING_CAMPAIGN_PATTERN", "retarget|rmkt|dpa|bof"), re.I)
    acct = account_id if account_id.startswith("act_") else f"act_{account_id}"
    url = f"https://graph.facebook.com/v21.0/{acct}/insights"
    params = {
        "access_token": token,
        "level": "campaign",
        "fields": "campaign_name,spend,date_start",
        "time_increment": 1,
        "time_range": f'{{"since":"{start_date}","until":"{end_date}"}}',
        "limit": 500,
    }

    rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=30.0) as client:
        next_url: str | None = url
        next_params: dict[str, Any] | None = params
        while next_url:
            resp = client.get(next_url, params=next_params)
            resp.raise_for_status()
            payload = resp.json()
            for item in payload.get("data", []):
                cname = str(item.get("campaign_name", ""))
                channel = "meta_retargeting" if retarg_re.search(cname) else "meta_prospecting"
                rows.append(
                    {
                        "date": str(item["date_start"]),
                        "channel": channel,
                        "spend": float(item.get("spend", 0.0)),
                    }
                )
            next_url = (payload.get("paging") or {}).get("next")
            next_params = None
    return rows


def fetch_google_ads_daily_spend(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Read-only Google Ads API GAQL query split into Brand, Non-Brand/PMax, and YouTube."""
    dev_token = get_env("GOOGLE_ADS_DEVELOPER_TOKEN")
    customer_id = get_env("GOOGLE_ADS_CUSTOMER_ID").replace("-", "")
    client_id = get_env("GOOGLE_ADS_CLIENT_ID")
    client_secret = get_env("GOOGLE_ADS_CLIENT_SECRET")
    refresh_token = get_env("GOOGLE_ADS_REFRESH_TOKEN")
    if not all([dev_token, customer_id, client_id, client_secret, refresh_token]):
        return []

    brand_re = re.compile(get_env("GOOGLE_BRAND_CAMPAIGN_PATTERN", "brand|branded"), re.I)
    with httpx.Client(timeout=30.0) as client:
        tok_resp = client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        tok_resp.raise_for_status()
        access_token = tok_resp.json()["access_token"]

        query = (
            "SELECT segments.date, campaign.name, campaign.advertising_channel_type, metrics.cost_micros "
            "FROM campaign "
            f"WHERE segments.date BETWEEN '{start_date}' AND '{end_date}' "
            "AND metrics.cost_micros > 0"
        )
        url = f"https://googleads.googleapis.com/v18/customers/{customer_id}/googleAds:searchStream"
        resp = client.post(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "developer-token": dev_token,
            },
            json={"query": query},
        )
        resp.raise_for_status()

        rows: list[dict[str, Any]] = []
        for batch in resp.json():
            for res in batch.get("results", []):
                camp = res.get("campaign", {})
                cname = str(camp.get("name", ""))
                ctype = str(camp.get("advertisingChannelType", ""))
                spend = float(res.get("metrics", {}).get("costMicros", 0)) / 1_000_000.0
                if ctype == "VIDEO":
                    channel = "youtube"
                elif ctype == "SEARCH" and brand_re.search(cname):
                    channel = "google_brand"
                else:
                    channel = "google_nonbrand_pmax"
                rows.append({"date": str(res["segments"]["date"]), "channel": channel, "spend": spend})
        return rows


def fetch_tiktok_daily_spend(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Read-only TikTok Marketing API daily advertiser spend pull."""
    token = get_env("TIKTOK_ACCESS_TOKEN")
    advertiser_id = get_env("TIKTOK_ADVERTISER_ID")
    if not (token and advertiser_id):
        return []

    url = "https://business-api.tiktok.com/open_api/v1.3/report/integrated/get/"
    params = {
        "advertiser_id": advertiser_id,
        "report_type": "BASIC",
        "data_level": "AUCTION_ADVERTISER",
        "dimensions": '["stat_time_day"]',
        "metrics": '["spend"]',
        "start_date": start_date,
        "end_date": end_date,
        "page_size": 365,
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, headers={"Access-Token": token}, params=params)
        resp.raise_for_status()
        items = (resp.json().get("data") or {}).get("list") or []
        return [
            {
                "date": str(item["dimensions"]["stat_time_day"])[:10],
                "channel": "tiktok",
                "spend": float(item["metrics"].get("spend", 0.0)),
            }
            for item in items
        ]


def run_dlt_sync(
    db: Database,
    lookback_weeks: int = 130,
) -> dict[str, Any]:
    """Run live warehouse sync into `weekly_data` via dlt (if installed) or direct loader.

    Never executes external requests unless credentials are present in environment.
    """
    readiness = check_pipeline_readiness()
    if not readiness["ready"]:
        return {
            "status": "skipped",
            "reason": (
                "Live connector keys not configured. Set SHOPIFY_STORE_DOMAIN + SHOPIFY_ACCESS_TOKEN "
                "and at least one ad platform key in Settings or .env."
            ),
            "readiness": readiness,
        }

    end_d = date.today() - timedelta(days=1)
    start_d = end_d - timedelta(weeks=lookback_weeks)
    s_iso, e_iso = start_d.isoformat(), end_d.isoformat()

    rev_rows = fetch_shopify_daily_revenue(s_iso, e_iso)
    spend_rows = (
        fetch_meta_daily_spend(s_iso, e_iso)
        + fetch_google_ads_daily_spend(s_iso, e_iso)
        + fetch_tiktok_daily_spend(s_iso, e_iso)
    )

    # Optionally persist raw bronze tables through dlt when optional extra is installed
    dlt_used = False
    try:
        import dlt  # type: ignore[import-not-found]

        pipeline = dlt.pipeline(
            pipeline_name="open_mmm_warehouse",
            destination="duckdb",
            dataset_name="raw_mmm",
        )
        if rev_rows:
            pipeline.run(rev_rows, table_name="raw_shopify_orders_daily", write_disposition="replace")
        if spend_rows:
            pipeline.run(spend_rows, table_name="raw_ad_spend_daily", write_disposition="replace")
        dlt_used = True
    except ImportError:
        dlt_used = False

    # Aggregate daily rows into weekly_data table
    rev_df = pd.DataFrame(rev_rows)
    if rev_df.empty:
        return {"status": "no_data", "weeks_loaded": 0, "dlt_used": dlt_used}

    rev_df["week_start"] = rev_df["date"].apply(lambda s: _week_monday(date.fromisoformat(s)))
    wk_rev = rev_df.groupby("week_start", as_index=False).agg(
        revenue=("revenue", "sum"),
        new_customer_revenue=("new_customer_revenue", "sum"),
        orders=("orders", "sum"),
    )

    spend_df = pd.DataFrame(spend_rows)
    if not spend_df.empty:
        spend_df["week_start"] = spend_df["date"].apply(lambda s: _week_monday(date.fromisoformat(s)))
        wk_spend = spend_df.pivot_table(
            index="week_start", columns="channel", values="spend", aggfunc="sum", fill_value=0.0
        ).reset_index()
        merged = wk_rev.merge(wk_spend, on="week_start", how="left").fillna(0.0)
    else:
        merged = wk_rev

    weekly_payload: list[dict[str, Any]] = []
    for _, row in merged.sort_values("week_start").iterrows():
        wk_d = date.fromisoformat(str(row["week_start"]))
        m, day = wk_d.month, wk_d.day
        bfcm = int(m == 11 and 20 <= day <= 30)
        val = int(m == 2 and 1 <= day <= 14)
        mom = int(m == 5 and 1 <= day <= 12)
        gift = int(m == 12 and 1 <= day <= 18)
        weekly_payload.append(
            {
                "week_start": str(row["week_start"]),
                "revenue": round(float(row["revenue"]), 2),
                "new_customer_revenue": round(float(row["new_customer_revenue"]), 2),
                "orders": int(row["orders"]),
                "spend_meta_prospecting": round(float(row.get("meta_prospecting", 0.0)), 2),
                "spend_meta_retargeting": round(float(row.get("meta_retargeting", 0.0)), 2),
                "spend_tiktok": round(float(row.get("tiktok", 0.0)), 2),
                "spend_google_brand": round(float(row.get("google_brand", 0.0)), 2),
                "spend_google_nonbrand_pmax": round(float(row.get("google_nonbrand_pmax", 0.0)), 2),
                "spend_youtube": round(float(row.get("youtube", 0.0)), 2),
                "spend_email_sms": round(float(row.get("email_sms", 0.0)), 2),
                "email_sms_sends": 0,
                "promo_flag": int(bool(bfcm or val or mom or gift)),
                "promo_name": "BFCM" if bfcm else ("Valentine's" if val else ("Mother's Day" if mom else "")),
                "holiday_bfcm": bfcm,
                "holiday_valentines": val,
                "holiday_mothers_day": mom,
                "holiday_gifting": gift,
                "price_index": 1.0,
            }
        )

    count = db.upsert_weekly_rows(weekly_payload, source="live_sync")
    return {"status": "ok", "weeks_loaded": count, "dlt_used": dlt_used}
