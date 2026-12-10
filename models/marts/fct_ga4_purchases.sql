-- One row per transaction. GA4 can record the same purchase more than once (thank-you page refresh).
-- Rule: keep the earliest event per transaction_id (ties broken by value, then session key, so the result is deterministic).
-- times_recorded counts the raw events; value_conflict flags a transaction whose events carry different values.
-- Purchase events without a transaction_id cannot be matched and are left out here (counted in the export).
with p as (
    select
        e.*,
        cast(e.transaction_id as varchar)                                   as txn_id,
        row_number() over (partition by e.transaction_id order by e.event_ts, e.event_value desc, e.session_key) as n,
        count(*) over (partition by e.transaction_id)                       as times_recorded,
        count(distinct e.event_value) over (partition by e.transaction_id)  as distinct_values
    from {{ ref('stg_ga4__events') }} e
    where e.event_name = 'purchase' and e.transaction_id is not null and e.transaction_id <> ''
)

select
    p.txn_id            as transaction_id,
    p.event_date        as purchase_date,
    p.event_ts          as purchase_ts,
    p.session_key,
    p.event_value       as ga4_revenue,
    p.times_recorded,
    p.distinct_values > 1 as value_conflict,
    s.channel_group,
    s.source,
    s.medium,
    s.campaign
from p
left join {{ ref('int_ga4__sessions') }} s using (session_key)
where p.n = 1
