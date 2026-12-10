-- Backend orders. Cash only counts when a cash-on-delivery order is actually delivered.
select
    order_id,
    cast(created_at as date)                          as order_date,
    created_at                                        as order_ts,
    total                                             as order_total,
    status,
    case when status = 'delivered' then total else 0 end as delivered_cash,
    channel                                           as order_channel,   -- web or whatsapp
    coalesce(utm_source, '(direct)')                  as utm_source,
    coalesce(utm_medium, '(none)')                    as utm_medium,
    utm_campaign
from {{ source('shop', 'shop_orders') }}
