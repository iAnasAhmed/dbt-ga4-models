-- Every web order from the backend matched to GA4 purchases by transaction ID.
-- Shows which orders GA4 missed, which GA4 purchases have no order, and how much cash really arrived.
with shop as (
    select * from {{ ref('stg_shop__orders') }} where order_channel = 'web'
),
ga as (
    select * from {{ ref('fct_ga4_purchases') }}
)

select
    coalesce(shop.order_id, ga.transaction_id)          as order_id,
    coalesce(shop.order_date, ga.purchase_date)         as order_date,
    shop.status,
    shop.order_total,
    shop.delivered_cash,
    ga.ga4_revenue,
    ga.times_recorded,
    coalesce(ga.channel_group, {{ channel_group('shop.utm_source', 'shop.utm_medium') }}) as channel_group,
    case
        when shop.order_id is null then 'ga4_only'
        when ga.transaction_id is null then 'missing_in_ga4'
        else 'matched'
    end                                                 as match_status
from shop
full outer join ga on ga.transaction_id = shop.order_id
