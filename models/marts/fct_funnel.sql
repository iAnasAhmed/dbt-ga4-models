-- Step reach per channel group: the share of ALL sessions in which each event happened at least once.
-- These are independent flags, not an ordered funnel (a session can add to cart without a recorded view_item).
select
    channel_group,
    count(*)                                   as sessions,
    sum(viewed_item)                           as viewed_item,
    sum(added_to_cart)                         as added_to_cart,
    sum(began_checkout)                        as began_checkout,
    sum(purchased)                             as purchased,
    round(sum(viewed_item)    * 100.0 / nullif(count(*), 0), 2) as view_reach_pct,
    round(sum(added_to_cart)  * 100.0 / nullif(count(*), 0), 2) as cart_reach_pct,
    round(sum(began_checkout) * 100.0 / nullif(count(*), 0), 2) as checkout_reach_pct,
    round(sum(purchased)      * 100.0 / nullif(count(*), 0), 2) as purchase_reach_pct
from {{ ref('int_ga4__sessions') }}
group by 1
