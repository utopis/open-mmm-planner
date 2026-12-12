-- =============================================================================
-- build_mmm_dataset.sql
-- Weekly MMM dataset aggregation + DTC holiday/promo calendar join.
--
-- Compatible with SQLite, DuckDB, and PostgreSQL (adjust DATE_TRUNC if needed).
-- Reuses the raw daily warehouse tables populated by pipelines/dlt_warehouse.py
-- (Shopify orders + Meta Ads + Google Ads + TikTok Ads + Klaviyo sends).
-- =============================================================================

WITH daily_revenue AS (
    SELECT
        DATE(order_date, 'weekday 1', '-7 days') AS week_start,
        SUM(gross_sales - discounts) AS revenue,
        SUM(CASE WHEN is_new_customer = 1 THEN gross_sales - discounts ELSE 0 END) AS new_customer_revenue,
        COUNT(DISTINCT order_id) AS orders,
        AVG(avg_unit_price_index) AS price_index
    FROM raw_shopify_orders_daily
    GROUP BY 1
),

daily_spend AS (
    SELECT
        DATE(spend_date, 'weekday 1', '-7 days') AS week_start,
        SUM(CASE WHEN platform = 'meta' AND channel_split = 'prospecting' THEN spend ELSE 0 END) AS spend_meta_prospecting,
        SUM(CASE WHEN platform = 'meta' AND channel_split = 'retargeting' THEN spend ELSE 0 END) AS spend_meta_retargeting,
        SUM(CASE WHEN platform = 'tiktok' THEN spend ELSE 0 END) AS spend_tiktok,
        SUM(CASE WHEN platform = 'google' AND channel_split = 'brand' THEN spend ELSE 0 END) AS spend_google_brand,
        SUM(CASE WHEN platform = 'google' AND channel_split = 'nonbrand_pmax' THEN spend ELSE 0 END) AS spend_google_nonbrand_pmax,
        SUM(CASE WHEN platform = 'youtube' THEN spend ELSE 0 END) AS spend_youtube,
        SUM(CASE WHEN platform = 'klaviyo' THEN spend ELSE 0 END) AS spend_email_sms,
        SUM(CASE WHEN platform = 'klaviyo' THEN sends ELSE 0 END) AS email_sms_sends
    FROM raw_ad_spend_daily
    GROUP BY 1
),

promo_calendar AS (
    SELECT
        week_start,
        MAX(promo_flag) AS promo_flag,
        MAX(promo_name) AS promo_name,
        MAX(CASE WHEN event_code = 'BFCM' THEN 1 ELSE 0 END) AS holiday_bfcm,
        MAX(CASE WHEN event_code = 'VALENTINES' THEN 1 ELSE 0 END) AS holiday_valentines,
        MAX(CASE WHEN event_code = 'MOTHERS_DAY' THEN 1 ELSE 0 END) AS holiday_mothers_day,
        MAX(CASE WHEN event_code = 'HOLIDAY_GIFTING' THEN 1 ELSE 0 END) AS holiday_gifting
    FROM ref_promo_calendar
    GROUP BY 1
)

SELECT
    r.week_start,
    ROUND(COALESCE(r.revenue, 0), 2) AS revenue,
    ROUND(COALESCE(r.new_customer_revenue, 0), 2) AS new_customer_revenue,
    COALESCE(r.orders, 0) AS orders,
    ROUND(COALESCE(s.spend_meta_prospecting, 0), 2) AS spend_meta_prospecting,
    ROUND(COALESCE(s.spend_meta_retargeting, 0), 2) AS spend_meta_retargeting,
    ROUND(COALESCE(s.spend_tiktok, 0), 2) AS spend_tiktok,
    ROUND(COALESCE(s.spend_google_brand, 0), 2) AS spend_google_brand,
    ROUND(COALESCE(s.spend_google_nonbrand_pmax, 0), 2) AS spend_google_nonbrand_pmax,
    ROUND(COALESCE(s.spend_youtube, 0), 2) AS spend_youtube,
    ROUND(COALESCE(s.spend_email_sms, 0), 2) AS spend_email_sms,
    COALESCE(s.email_sms_sends, 0) AS email_sms_sends,
    COALESCE(p.promo_flag, 0) AS promo_flag,
    COALESCE(p.promo_name, '') AS promo_name,
    COALESCE(p.holiday_bfcm, 0) AS holiday_bfcm,
    COALESCE(p.holiday_valentines, 0) AS holiday_valentines,
    COALESCE(p.holiday_mothers_day, 0) AS holiday_mothers_day,
    COALESCE(p.holiday_gifting, 0) AS holiday_gifting,
    ROUND(COALESCE(r.price_index, 1.0), 4) AS price_index
FROM daily_revenue r
LEFT JOIN daily_spend s ON r.week_start = s.week_start
LEFT JOIN promo_calendar p ON r.week_start = p.week_start
ORDER BY r.week_start ASC;
