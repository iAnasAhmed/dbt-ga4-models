{# Cross-database helpers. The same models run on the local DuckDB demo and on a real BigQuery GA4 export. #}

{# Read one event parameter: ga4_param('ga_session_id', 'int') -> its int_value #}
{% macro ga4_param(key, type='string') -%}
  {{ return(adapter.dispatch('ga4_param', 'ga4_nour')(key, type)) }}
{%- endmacro %}

{% macro default__ga4_param(key, type) -%}
  list_filter(event_params, lambda p: p.key = '{{ key }}')[1].value.{{ type }}_value
{%- endmacro %}

{% macro bigquery__ga4_param(key, type) -%}
  (select value.{{ type }}_value from unnest(event_params) where key = '{{ key }}' limit 1)
{%- endmacro %}

{# event_date 'YYYYMMDD' -> date #}
{% macro ga4_date(col) -%}
  {{ return(adapter.dispatch('ga4_date', 'ga4_nour')(col)) }}
{%- endmacro %}
{% macro default__ga4_date(col) -%} cast(strptime({{ col }}, '%Y%m%d') as date) {%- endmacro %}
{% macro bigquery__ga4_date(col) -%} parse_date('%Y%m%d', {{ col }}) {%- endmacro %}

{# event_timestamp (microseconds since epoch) -> timestamp #}
{% macro ga4_ts(col) -%}
  {{ return(adapter.dispatch('ga4_ts', 'ga4_nour')(col)) }}
{%- endmacro %}
{% macro default__ga4_ts(col) -%} make_timestamp({{ col }}) {%- endmacro %}
{% macro bigquery__ga4_ts(col) -%} timestamp_micros({{ col }}) {%- endmacro %}

{# GA4-style default channel group, simplified for an Egyptian store (WhatsApp links count as referral) #}
{% macro channel_group(source, medium) -%}
  case
    when {{ source }} = '(direct)' and {{ medium }} in ('(none)', '(not set)') then 'Direct'
    when {{ medium }} in ('cpc', 'ppc', 'paid_search') then 'Paid Search'
    when {{ medium }} in ('paid_social', 'paidsocial', 'social_paid') then 'Paid Social'
    when {{ medium }} = 'organic' then 'Organic Search'
    when {{ medium }} in ('social', 'social_organic') then 'Organic Social'
    when {{ medium }} = 'email' then 'Email'
    when {{ medium }} = 'referral' then 'Referral'
    else 'Unassigned'
  end
{%- endmacro %}

{# Keep generated schema names clean: staging, intermediate, marts #}
{% macro generate_schema_name(custom_schema_name, node) -%}
  {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
