{{ config(severity = 'warn') }}
-- Warns when GA4 purchase value is more than the tolerance away from modeled delivered COD cash, or when GA4
-- reports value while no cash was delivered (the gap is then N/A, not infinity).
-- Expected for a cash-on-delivery store: GA4 counts refused and cancelled orders and misses some delivered ones.
select
    sum(ga4_revenue)    as ga4_revenue,
    sum(delivered_cash) as delivered_cash,
    round((sum(ga4_revenue) / nullif(sum(delivered_cash), 0) - 1) * 100, 1) as gap_pct
from {{ ref('fct_daily_reconciliation') }}
having (sum(delivered_cash) = 0 and sum(ga4_revenue) > 0)
    or abs(sum(ga4_revenue) / nullif(sum(delivered_cash), 0) - 1) * 100 > {{ var('revenue_tolerance_pct') }}
