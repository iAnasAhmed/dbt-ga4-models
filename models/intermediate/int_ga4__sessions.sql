-- One row per session. Traffic source comes from the session's first event.
with ev as (
    select * from {{ ref('stg_ga4__events') }}
),

first_event as (
    select session_key, source, medium, campaign, page_location as landing_page, device_category, city
    from (
        select *, row_number() over (partition by session_key order by event_ts, case when event_name = 'session_start' then 0 else 1 end, event_name) as rn  -- ties: session_start first, then by name
        from ev
    ) where rn = 1
)

select
    e.session_key,
    min(e.user_pseudo_id)                                              as user_pseudo_id,
    min(e.event_date)                                                  as session_date,
    min(e.event_ts)                                                    as session_start_ts,
    f.source, f.medium, f.campaign, f.landing_page, f.device_category, f.city,
    {{ channel_group('f.source', 'f.medium') }}                        as channel_group,
    count(*)                                                           as events,
    sum(case when e.event_name = 'page_view' then 1 else 0 end)        as page_views,
    max(case when e.event_name = 'view_item' then 1 else 0 end)        as viewed_item,
    max(case when e.event_name = 'add_to_cart' then 1 else 0 end)      as added_to_cart,
    max(case when e.event_name = 'begin_checkout' then 1 else 0 end)   as began_checkout,
    max(case when e.event_name = 'purchase' then 1 else 0 end)         as purchased,
    case when count(*) > 2 or sum(coalesce(e.engagement_time_msec, 0)) >= 10000 then 1 else 0 end as engaged
from ev e
join first_event f using (session_key)
group by e.session_key, f.source, f.medium, f.campaign, f.landing_page, f.device_category, f.city
