-- Fails if GA4 recorded fewer than 80% of eligible web orders over the whole period (a broken tag or consent setup).
-- Capture = matched web orders / all web orders from the backend. WhatsApp orders are not eligible.
-- With no eligible web orders the rate is N/A and the test returns nothing (there is nothing to check).
select
    sum(ga4_purchases_matched) * 100.0 / nullif(sum(web_orders), 0) as capture_rate_pct
from {{ ref('fct_daily_reconciliation') }}
having sum(ga4_purchases_matched) * 100.0 / nullif(sum(web_orders), 0) < 80
