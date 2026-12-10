-- Daily performance per channel group, from GA4 sessions and de-duplicated purchases.
with s as (
    select session_date as d, channel_group,
           count(*) as sessions, count(distinct user_pseudo_id) as daily_users, sum(engaged) as engaged_sessions
    from {{ ref('int_ga4__sessions') }}
    group by 1, 2
),
p as (
    select purchase_date as d, channel_group, count(*) as purchases, sum(ga4_revenue) as ga4_revenue
    from {{ ref('fct_ga4_purchases') }}
    group by 1, 2
)

select
    s.d                                      as date,
    s.channel_group,
    s.sessions,
    s.daily_users,   -- distinct within the day only: do not add up across days
    s.engaged_sessions,
    coalesce(p.purchases, 0)                 as purchases,
    coalesce(p.ga4_revenue, 0)               as ga4_revenue,
    round(coalesce(p.purchases, 0) * 100.0 / nullif(s.sessions, 0), 2) as conversion_rate_pct
from s
left join p on p.d = s.d and p.channel_group = s.channel_group
