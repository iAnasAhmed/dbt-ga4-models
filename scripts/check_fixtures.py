"""Deterministic checks that the build gates behave as documented, on tiny synthetic fixtures.

  low_capture   7 of 10 web orders reach GA4   -> capture test FAILS and `dbt build` exits non-zero
  expected_gap  all orders in GA4, 3 refused   -> cash-gap test WARNS and `dbt build` still exits 0
  no_web_orders only WhatsApp orders           -> capture and gap are N/A: both tests pass, build exits 0

Everything is written to a temporary folder and removed afterwards.
Run from 12-dbt-ga4:  .venv\\Scripts\\python scripts\\check_fixtures.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent.parent
DBT = str(Path(sys.executable).parent / ("dbt.exe" if os.name == "nt" else "dbt"))
TZ = timezone(timedelta(hours=3))
EV_COLS = """{event_date: 'VARCHAR', event_timestamp: 'BIGINT', event_name: 'VARCHAR',
  event_params: 'STRUCT(key VARCHAR, value STRUCT(string_value VARCHAR, int_value BIGINT, double_value DOUBLE))[]',
  user_pseudo_id: 'VARCHAR', device: 'STRUCT(category VARCHAR)', geo: 'STRUCT(country VARCHAR, city VARCHAR)',
  collected_traffic_source: 'STRUCT(manual_source VARCHAR, manual_medium VARCHAR, manual_campaign_name VARCHAR)',
  ecommerce: 'STRUCT(transaction_id VARCHAR, purchase_revenue DOUBLE)',
  items: 'STRUCT(item_id VARCHAR, item_name VARCHAR, price DOUBLE, quantity BIGINT)[]'}"""
OR_COLS = "{order_id: 'VARCHAR', created_at: 'TIMESTAMPTZ', total: 'DOUBLE', status: 'VARCHAR', utm_source: 'VARCHAR', utm_medium: 'VARCHAR', utm_campaign: 'VARCHAR', channel: 'VARCHAR'}"


def p(key, v):
    kind = "int" if isinstance(v, int) else "double" if isinstance(v, float) else "string"
    val = {"string_value": None, "int_value": None, "double_value": None}
    val[f"{kind}_value"] = v
    return {"key": key, "value": val}


def session(events, i, t, purchase=None):
    def ev(name, sec, extra=()):
        ts = t + timedelta(seconds=sec)
        events.append({"event_date": ts.strftime("%Y%m%d"), "event_timestamp": int(ts.timestamp() * 1e6), "event_name": name,
                       "event_params": [p("ga_session_id", 1000 + i), p("engagement_time_msec", 5000), *extra], "user_pseudo_id": f"u{i}",
                       "device": {"category": "mobile"}, "geo": {"country": "Egypt", "city": "Cairo"},
                       "collected_traffic_source": {"manual_source": "(direct)", "manual_medium": "(none)", "manual_campaign_name": None},
                       "ecommerce": None, "items": []})
    ev("session_start", 0); ev("page_view", 5)
    if purchase:
        oid, value = purchase
        ev("view_item", 10); ev("add_to_cart", 20); ev("begin_checkout", 30)
        ev("purchase", 40, (p("transaction_id", oid), p("value", float(value))))


def build_fixture(folder, name, orders, in_ga4):
    events, rows = [], []
    t0 = datetime(2026, 7, 1, 12, tzinfo=TZ)
    for i, (oid, total, status, channel) in enumerate(orders):
        t = t0 + timedelta(hours=i)
        rows.append({"order_id": oid, "created_at": t.isoformat(), "total": float(total), "status": status, "utm_source": None, "utm_medium": None, "utm_campaign": None, "channel": channel})
        if channel == "web":
            session(events, i, t, (oid, total) if oid in in_ga4 else None)
    for j in range(3):  # sessions with no order, so the event source is never empty
        session(events, 100 + j, t0 + timedelta(minutes=j))
    ev_f, or_f = folder / f"{name}_events.jsonl", folder / f"{name}_orders.jsonl"
    ev_f.write_text("\n".join(json.dumps(e) for e in events))
    or_f.write_text("\n".join(json.dumps(o) for o in rows))
    db = folder / f"{name}.duckdb"
    con = duckdb.connect(str(db))
    con.execute("create schema raw")
    con.execute(f"create table raw.events as select * from read_json('{ev_f.as_posix()}', format='newline_delimited', columns={EV_COLS})")
    con.execute(f"create table raw.shop_orders as select * from read_json('{or_f.as_posix()}', format='newline_delimited', columns={OR_COLS})")
    con.close()
    return db


def run(folder, name, db):
    tp = folder / f"target_{name}"
    r = subprocess.run([DBT, "build", "--profiles-dir", ".", "--target", "fixture", "--target-path", str(tp), "--log-path", str(folder / "logs")],
                       cwd=HERE, env={**os.environ, "FIXTURE_DB": str(db)}, capture_output=True, text=True)
    res = json.loads((tp / "run_results.json").read_text())["results"]
    status = {x["unique_id"].split(".")[2]: x["status"] for x in res if x["unique_id"].startswith("test.")}
    return r.returncode, status


CASES = {
    "low_capture": ([(f"F{i}", 100, "delivered", "web") for i in range(10)], {f"F{i}" for i in range(7)}),
    "expected_gap": ([(f"G{i}", 100, "refused" if i < 3 else "delivered", "web") for i in range(10)], {f"G{i}" for i in range(10)}),
    "no_web_orders": ([(f"W{i}", 100, "delivered", "whatsapp") for i in range(3)], set()),
}
EXPECT = {  # (dbt exit code is non-zero?, capture test status, cash-gap test status)
    "low_capture": (True, "fail", "warn"),
    "expected_gap": (False, "pass", "warn"),
    "no_web_orders": (False, "pass", "pass"),
}

folder = Path(tempfile.mkdtemp(prefix="ga4_fixtures_"))
ok = True
try:
    for name, (orders, in_ga4) in CASES.items():
        code, st = run(folder, name, build_fixture(folder, name, orders, in_ga4))
        got = (code != 0, st.get("assert_ga4_capture_rate_above_80"), st.get("warn_ga4_revenue_vs_delivered_cash"))
        others = {k: v for k, v in st.items() if k not in ("assert_ga4_capture_rate_above_80", "warn_ga4_revenue_vs_delivered_cash") and v != "pass"}
        good = got == EXPECT[name] and not others
        ok &= good
        print(f"[{'ok' if good else 'FAIL'}] {name}: dbt exit {code}, capture test {got[1]}, cash-gap test {got[2]}" + (f", other non-pass {others}" if others else ""))
finally:
    shutil.rmtree(folder, ignore_errors=True)
sys.exit(0 if ok else 1)
