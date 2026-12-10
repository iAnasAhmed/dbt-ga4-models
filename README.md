# GA4 dbt models, tested

[![CI](https://github.com/iAnasAhmed/dbt-ga4-models/actions/workflows/ci.yml/badge.svg)](https://github.com/iAnasAhmed/dbt-ga4-models/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A dbt project that turns GA4-shaped events into sessions, a shopping funnel and de-duplicated purchases, then matches them to the store's cash-on-delivery orders. The point: check whether GA4 recorded the purchases, and what part of its value became cash, before anyone treats GA4 revenue as cash.

**Status:** runs locally on **DuckDB** with **synthetic** data. A BigQuery target exists in `profiles.yml`, but it is **unverified**: it has never been run against a real GA4 export.

## Models
| Layer | Model | What it does |
|---|---|---|
| Staging | `stg_ga4__events` | Unnests `event_params`; builds the session key |
| Staging | `stg_shop__orders` | Store orders; `delivered_cash` is 0 unless a COD order was delivered |
| Intermediate | `int_ga4__sessions` | One row per session: source from the first event, channel group, funnel flags, engagement |
| Marts | `fct_ga4_purchases` | One row per transaction ID, with `times_recorded` and `value_conflict` |
| Marts | `fct_daily_channel` | Daily sessions, daily users, purchases and GA4 value per channel group |
| Marts | `fct_funnel` | Step reach per channel: share of all sessions that reached each step |
| Marts | `fct_purchase_reconciliation` | Each web order matched to GA4: matched / missing_in_ga4 / ga4_only |
| Marts | `fct_daily_reconciliation` | Daily GA4 capture rate, GA4 value and delivered cash |

## Definitions
- **Session key:** `user_pseudo_id` + `ga_session_id`. If `ga_session_id` is missing, the event date is used instead (`nosid-<date>`).
- **Session source and channel:** taken from the session's first event. Ties on the same timestamp: `session_start` first, then by event name. Channel groups come from the `channel_group` macro (source/medium rules). They are close to, but not the same as, GA4's default channel groups.
- **Purchase de-duplication:** one row per `transaction_id`. The kept event is the earliest; ties go to the higher value, then the session key. Events with no or empty `transaction_id` are dropped and counted. `value_conflict` is true when copies of one transaction have different values.
- **Capture rate:** matched web orders ÷ all web orders. N/A when there are no web orders. WhatsApp orders are left out because they never pass through the website.
- **Delivered cash:** modeled from the order status in the store data. It is not courier or bank settlement data.
- **Funnel:** step reach, the share of all sessions in the channel that reached view item, add to cart, checkout and purchase. Not step-to-step conversion.
- **Users:** `daily_users` must not be added across days or channels. Totals use distinct `user_pseudo_id`.
- **Not GA4 interface parity:** these numbers come from export-shaped events and will not exactly match GA4 reports (sampling, thresholds, consent modeling and attribution are different).

## Tests
- **22 data tests:** unique / not-null / accepted values / relationships on keys, plus custom tests.
  - `assert_ga4_capture_rate_above_80` **fails the build** when GA4 records under 80% of web orders.
  - `warn_ga4_revenue_vs_delivered_cash` is **warn only**: it reports when GA4 value is more than 5% away from delivered cash, or when there is GA4 value but no delivered cash.
- **4 unit tests** with fixed inputs: de-duplication and missing IDs, the three match states, funnel step reach, and session source tie-break.
- **Fixture checks** (`scripts/check_fixtures.py`) build three tiny databases in a temp folder and check the gates: low capture fails the build, an expected cash gap only warns, and no web orders gives N/A without failing.

## Results (synthetic data: 2 Jul to 29 Sep 2026, 90 days)
- 122,015 events, 43,221 sessions, 18,930 distinct users. 2,057 orders: 1,913 web and 144 WhatsApp.
- GA4 recorded **1,699 of 1,913** web orders (**88.8%**). 214 never sent a purchase event.
- 1,741 raw purchase events → 1,699 transactions: **42** extra events on 42 transactions. 0 with conflicting values, 0 without an ID.
- GA4 value 2,311,580 EGP vs delivered cash 2,061,790 EGP: **+12.1%** (249,790 EGP). It breaks down as:
  - +357,890 refused at the door but counted in GA4 (273 orders)
  - +133,230 cancelled but counted in GA4 (92 orders)
  - −241,330 delivered orders GA4 never saw (176 orders)
  - 0 value differences, 0 GA4-only purchases, 0 unexplained
- `dbt build`: PASS=33, WARN=1 (the cash-gap warning, by design), ERROR=0. That is 8 models, 22 data tests and 4 unit tests.

## Run locally (Python 3.12)
Run the steps in this order. `dbt docs generate` overwrites `target/run_results.json`, so the export refuses to run after it.
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python scripts\generate_ga4.py
.venv\Scripts\dbt build --profiles-dir .
.venv\Scripts\python scripts\export_results.py
.venv\Scripts\python scripts\check_fixtures.py
```
`export_results.py` writes an aggregate-only `summary.json` (no user IDs, order IDs or events) to `data/`. That file is the only thing the portfolio page reads.

Optional: `.venv\Scripts\dbt docs generate --profiles-dir .` for a local docs site. It is **not published**: the manifest and catalog have not been reviewed for the public build.

## BigQuery (unverified)
Planned steps, never run against a real export:
1. Link GA4 to BigQuery in GA4 Admin (events land in `analytics_<property_id>`).
2. `pip install dbt-bigquery`, set `GCP_PROJECT`, sign in with `gcloud auth application-default login`.
3. `dbt build --profiles-dir . --target bigquery --vars '{ga4_schema: analytics_123456789, ga4_table: "events_*"}'`

The SQL differences go through `adapter.dispatch` macros. The store orders source expects a `raw.shop_orders` table with the same columns as the demo. Built on dbt Core 1.12.6 with dbt-duckdb 1.11.0.
