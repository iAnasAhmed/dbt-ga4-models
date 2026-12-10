-- Daily view of GA4 vs the backend: how much GA4 sees, and how far its revenue is from delivered cash.
with r as (select * from {{ ref('fct_purchase_reconciliation') }}),
raw_purchases as (
    select event_date as d, count(*) as raw_purchase_events
    from {{ ref('stg_ga4__events') }} where event_name = 'purchase'
    group by 1
),
other as (
    select order_date as d, count(*) as whatsapp_orders, sum(order_total) as whatsapp_revenue
    from {{ ref('stg_shop__orders') }} where order_channel = 'whatsapp'
    group by 1
)

select
    r.order_date                                                              as date,
    sum(case when r.match_status <> 'ga4_only' then 1 else 0 end)             as web_orders,
    sum(case when r.match_status = 'matched' then 1 else 0 end)               as ga4_purchases_matched,
    sum(case when r.match_status = 'missing_in_ga4' then 1 else 0 end)        as missing_in_ga4,
    coalesce(max(rp.raw_purchase_events), 0)                                  as raw_purchase_events,
    round(sum(case when r.match_status = 'matched' then 1 else 0 end) * 100.0
          / nullif(sum(case when r.match_status <> 'ga4_only' then 1 else 0 end), 0), 2) as ga4_capture_rate_pct,
    coalesce(sum(r.ga4_revenue), 0)                                           as ga4_revenue,
    coalesce(sum(r.order_total), 0)                                           as web_order_value,
    coalesce(sum(r.delivered_cash), 0)                                        as delivered_cash,
    coalesce(max(o.whatsapp_orders), 0)                                       as whatsapp_orders
from r
left join raw_purchases rp on rp.d = r.order_date
left join other o on o.d = r.order_date
group by r.order_date
