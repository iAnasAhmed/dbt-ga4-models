"""Run right after `dbt build` (before `dbt docs generate`, which overwrites target/run_results.json).

Exports an allowlisted, aggregate-only summary for the portfolio page:
  data/summary.json  (and, inside the portfolio workspace, the copy its page reads)
Nothing row-level (no user IDs, order IDs or events), no manifest/catalog, no docs bundle.
"""
import json
import sys
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent.parent
T = HERE / "target"
run = json.loads((T / "run_results.json").read_text())
if run.get("args", {}).get("which") != "build":
    sys.exit("target/run_results.json is not from `dbt build` (docs generate overwrites it). Run `dbt build` again, then this script.")
man = json.loads((T / "manifest.json").read_text())

con = duckdb.connect(str(HERE / "data" / "ga4.duckdb"), read_only=True)
q = lambda sql: [dict(zip([d[0] for d in con.description], r)) for r in con.execute(sql).fetchall()]
one = lambda sql: q(sql)[0]
pct = lambda a, b: round(a * 100.0 / b, 1) if b else None  # N/A instead of 0 or infinity

tot = one("""
select (select count(*) from raw.events) as events,
       (select count(*) from intermediate.int_ga4__sessions) as sessions,
       (select count(distinct user_pseudo_id) from intermediate.int_ga4__sessions) as distinct_users,
       (select count(*) from staging.stg_ga4__events where event_name = 'purchase') as raw_purchase_events,
       (select count(*) from staging.stg_ga4__events where event_name = 'purchase' and (transaction_id is null or transaction_id = '')) as purchase_events_without_id,
       (select count(*) from marts.fct_ga4_purchases) as ga4_transactions,
       (select coalesce(sum(times_recorded - 1), 0) from marts.fct_ga4_purchases) as extra_purchase_events,
       (select count(*) from marts.fct_ga4_purchases where times_recorded > 1) as transactions_recorded_more_than_once,
       (select count(*) from marts.fct_ga4_purchases where value_conflict) as transactions_with_conflicting_values,
       (select count(*) from marts.fct_purchase_reconciliation where match_status <> 'ga4_only') as web_orders,
       (select count(*) from marts.fct_purchase_reconciliation where match_status = 'matched') as matched,
       (select count(*) from marts.fct_purchase_reconciliation where match_status = 'missing_in_ga4') as missing_in_ga4,
       (select count(*) from marts.fct_purchase_reconciliation where match_status = 'ga4_only') as ga4_only,
       (select count(*) from staging.stg_shop__orders where order_channel = 'whatsapp') as whatsapp_orders,
       (select coalesce(round(sum(ga4_revenue)), 0) from marts.fct_ga4_purchases) as ga4_revenue,
       (select coalesce(round(sum(delivered_cash)), 0) from staging.stg_shop__orders where order_channel = 'web') as web_delivered_cash,
       (select coalesce(round(sum(order_total)), 0) from staging.stg_shop__orders where order_channel = 'web') as web_order_value
""")
tot["capture_rate_pct"] = pct(tot["matched"], tot["web_orders"])
tot["revenue_gap_pct"] = round((tot["ga4_revenue"] / tot["web_delivered_cash"] - 1) * 100, 1) if tot["web_delivered_cash"] else None

# Revenue bridge: GA4 purchase value -> modeled delivered COD cash (web orders), components add up to the gap.
b = one("""
select
  coalesce(sum(case when match_status = 'matched' then ga4_revenue - order_total end), 0)                       as matched_value_differences,
  coalesce(sum(case when match_status = 'matched' and status = 'refused' then order_total end), 0)                as matched_refused,
  coalesce(sum(case when match_status = 'matched' and status = 'cancelled' then order_total end), 0)              as matched_cancelled,
  coalesce(sum(case when match_status = 'ga4_only' then ga4_revenue end), 0)                                       as ga4_only_value,
  coalesce(sum(case when match_status = 'missing_in_ga4' then delivered_cash end), 0)                              as missing_in_ga4_delivered_cash,
  count(*) filter (where match_status = 'matched' and status = 'refused')                                          as matched_refused_orders,
  count(*) filter (where match_status = 'matched' and status = 'cancelled')                                        as matched_cancelled_orders,
  count(*) filter (where match_status = 'missing_in_ga4' and status = 'delivered')                                 as missing_delivered_orders
from marts.fct_purchase_reconciliation
""")
gap = tot["ga4_revenue"] - tot["web_delivered_cash"]
parts = b["matched_value_differences"] + b["matched_refused"] + b["matched_cancelled"] + b["ga4_only_value"] - b["missing_in_ga4_delivered_cash"]
bridge = {**{k: round(v) for k, v in b.items()}, "gap": round(gap), "unexplained": round(gap - parts)}
if bridge["unexplained"] != 0:
    sys.exit(f"Revenue bridge does not add up: unexplained {bridge['unexplained']}")

daily = q("select strftime(date, '%Y-%m-%d') as date, web_orders, ga4_purchases_matched, missing_in_ga4, raw_purchase_events, ga4_capture_rate_pct, round(ga4_revenue) as ga4_revenue, round(delivered_cash) as delivered_cash from marts.fct_daily_reconciliation order by date")
funnel = q("select channel_group, sessions, view_reach_pct, cart_reach_pct, checkout_reach_pct, purchase_reach_pct from marts.fct_funnel order by sessions desc")
channels = q("""select s.channel_group, count(*) as sessions, count(distinct s.user_pseudo_id) as distinct_users,
                coalesce(p.purchases, 0) as purchases, round(coalesce(p.rev, 0)) as ga4_revenue,
                round(coalesce(p.purchases, 0) * 100.0 / count(*), 2) as conversion_rate_pct
                from intermediate.int_ga4__sessions s
                left join (select channel_group, count(*) as purchases, sum(ga4_revenue) as rev from marts.fct_ga4_purchases group by 1) p using (channel_group)
                group by s.channel_group, p.purchases, p.rev order by sessions desc""")
cash = q("""select channel_group, count(*) filter (where match_status <> 'ga4_only') as orders, round(coalesce(sum(ga4_revenue), 0)) as ga4_revenue,
            round(coalesce(sum(delivered_cash), 0)) as delivered_cash, count(*) filter (where status = 'refused') as refused
            from marts.fct_purchase_reconciliation group by 1 order by orders desc""")
con.close()

tests, unit_tests, models = [], [], []
for r in run["results"]:
    uid = r["unique_id"]
    node = man["nodes"].get(uid) or man.get("unit_tests", {}).get(uid, {})
    if uid.startswith("test."):
        sev = node.get("config", {}).get("severity", "ERROR").lower()
        tests.append({"name": node.get("name", uid), "status": r["status"], "severity": sev, "model": (node.get("depends_on", {}).get("nodes") or [""])[-1].split(".")[-1]})
    elif uid.startswith("unit_test."):
        unit_tests.append({"name": node.get("name", uid.split(".")[-1]), "status": r["status"], "model": node.get("model", "")})
    elif uid.startswith("model."):
        models.append({"name": node["name"], "status": r["status"], "materialized": node["config"]["materialized"]})

lineage = []
for uid, node in {**man["nodes"], **man["sources"]}.items():
    if uid.startswith(("model.", "source.")):
        lineage.append({"id": uid, "name": node["name"] if uid.startswith("model.") else f'{node["source_name"]}.{node["name"]}',
                        "layer": "source" if uid.startswith("source.") else node["fqn"][1],
                        "parents": [p for p in man["parent_map"].get(uid, []) if p.startswith(("model.", "source."))],
                        "description": node.get("description", "")})

count = lambda xs: {s: sum(1 for t in xs if t["status"] == s) for s in ("pass", "warn", "fail", "error")}
out = {"synthetic": True, "dbt_version": man["metadata"]["dbt_version"], "adapter": man["metadata"]["adapter_type"], "built_at": run["metadata"]["generated_at"],
       "totals": tot, "bridge": bridge, "daily": daily, "funnel": funnel, "channels": channels, "cash_by_channel": cash,
       "tests": tests, "unit_tests": unit_tests, "models": models, "lineage": lineage,
       "test_counts": count(tests), "unit_test_counts": count(unit_tests)}
text = json.dumps(out, indent=1, default=str)
(HERE / "data" / "summary.json").write_text(text)
# Inside the portfolio workspace, also refresh the copy its page reads. Run alone, this is skipped.
if (HERE.parent / "web" / "public").is_dir():
    pub = HERE.parent / "web" / "public" / "12-dbt-ga4" / "data"
    pub.mkdir(parents=True, exist_ok=True)
    (pub / "summary.json").write_text(text)
print(f"summary.json: capture {tot['capture_rate_pct']}%, extra purchase events {tot['extra_purchase_events']} on {tot['transactions_recorded_more_than_once']} transactions, "
      f"GA4 vs delivered cash {tot['revenue_gap_pct']:+}% | tests {out['test_counts']} | unit tests {out['unit_test_counts']} | bridge {bridge}")
