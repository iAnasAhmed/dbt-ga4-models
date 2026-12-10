-- One row per GA4 event, with the parameters we use pulled out of the nested event_params array.
with src as (
    select * from {{ source('ga4', 'events') }}
)

select
    {{ ga4_date('event_date') }}                                   as event_date,
    {{ ga4_ts('event_timestamp') }}                                as event_ts,
    event_name,
    user_pseudo_id,
    {{ ga4_param('ga_session_id', 'int') }}                        as ga_session_id,
    -- Session key: user + ga_session_id (the ID alone is not unique across users). Events with no
    -- ga_session_id are grouped per user per day into a 'nosid' session instead of being dropped.
    user_pseudo_id || '-' || coalesce(cast({{ ga4_param('ga_session_id', 'int') }} as varchar), 'nosid-' || event_date) as session_key,
    {{ ga4_param('page_location') }}                               as page_location,
    {{ ga4_param('transaction_id') }}                              as transaction_id,
    {{ ga4_param('value', 'double') }}                             as event_value,
    {{ ga4_param('engagement_time_msec', 'int') }}                 as engagement_time_msec,
    coalesce(collected_traffic_source.manual_source, '(direct)')   as source,
    coalesce(collected_traffic_source.manual_medium, '(none)')     as medium,
    collected_traffic_source.manual_campaign_name                  as campaign,
    device.category                                                as device_category,
    geo.city                                                       as city
from src
