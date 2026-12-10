"""Generate 90 days of GA4-export-shaped events and backend (Shopify) orders into a local DuckDB file.

The event table uses the same column and nested-field names as the GA4 BigQuery export
(event_date, event_timestamp in microseconds, event_params[key, value.string_value/int_value/double_value],
user_pseudo_id, device, geo, collected_traffic_source, ecommerce, items), so the dbt models are the
ones you would run on a real export, apart from small SQL dialect differences handled by macros.

Planted real-world problems the models must catch:
  - about 12% of real orders never reach GA4 (ad blockers, closed tab before the thank-you page)
  - about 3% of purchases fire twice (thank-you page refresh)
  - cash-on-delivery refusals exist only in the backend
  - a few phone/WhatsApp orders exist only in the backend

Output: data/ga4.duckdb with schemas raw.events and raw.shop_orders
"""
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb

random.seed(1212)
HERE = Path(__file__).resolve().parent.parent
DATA = HERE / "data"
DATA.mkdir(exist_ok=True)
START = datetime(2026, 7, 2, tzinfo=timezone(timedelta(hours=3)))
DAYS = 90
PRODUCTS = [("NH-1015", "Fjord Blue", 890), ("NH-1022", "Northern Lights", 1050), ("NH-1016", "Canyon Dusk", 790),
            ("NH-1039", "Valley Falls", 690), ("NH-1051", "Still Lake", 740), ("NH-1069", "Jellyfish", 960),
            ("NH-1043", "Forest Valley", 820), ("NH-1080", "Strawberries", 590)]
# source, medium, campaign, share of sessions, purchase rate per session
CHANNELS = [("facebook", "paid_social", "Prospecting_Broad", 0.30, 0.020), ("instagram", "paid_social", "Retargeting_30d", 0.10, 0.045),
            ("tiktok", "paid_social", "Spark_Ads_UGC", 0.14, 0.012), ("google", "organic", None, 0.16, 0.030),
            ("google", "cpc", "Search_Brand", 0.06, 0.060), ("(direct)", "(none)", None, 0.14, 0.035),
            ("newsletter", "email", "Weekly_Drop", 0.05, 0.050), ("wa.me", "referral", None, 0.05, 0.040)]
CITIES = ["Cairo", "Giza", "Alexandria", "Mansoura", "Tanta", "Zagazig", "Asyut", "Ismailia"]


def param(key, v):
    if isinstance(v, int):
        return {"key": key, "value": {"string_value": None, "int_value": v, "double_value": None}}
    if isinstance(v, float):
        return {"key": key, "value": {"string_value": None, "int_value": None, "double_value": v}}
    return {"key": key, "value": {"string_value": v, "int_value": None, "double_value": None}}


events, orders = [], []
order_seq = 700000
users = [f"{random.randint(10**8, 10**9)}.{random.randint(10**9, 2 * 10**9)}" for _ in range(22000)]
for d in range(DAYS):
    day = START + timedelta(days=d)
    n_sessions = int(380 * (1 + 0.004 * d) * random.uniform(0.85, 1.15) * (1.2 if day.weekday() in (3, 4) else 1))
    for _ in range(n_sessions):
        src, med, camp, _, pr = random.choices(CHANNELS, weights=[c[3] for c in CHANNELS])[0]
        user = random.choice(users)
        sid = random.randint(10**9, 2 * 10**9)
        t = day + timedelta(seconds=random.randint(8 * 3600, 23 * 3600))
        device = random.choices(["mobile", "desktop", "tablet"], [0.82, 0.15, 0.03])[0]
        city = random.choice(CITIES)
        cts = {"manual_source": src, "manual_medium": med, "manual_campaign_name": camp}
        landing = random.choice(["/", "/collections/all", "/products/valley-falls", "/products/northern-lights", "/blog/wall-art-guide"])
        num = 0

        def ev(name, extra=None, ecommerce=None, items=None):
            global num
            nonlocal_t = t + timedelta(seconds=num * random.randint(5, 60))
            params = [param("ga_session_id", sid), param("ga_session_number", random.randint(1, 4)), param("page_location", f"https://nourhome.example{landing}"),
                      param("engagement_time_msec", random.randint(500, 40000))]
            if num == 0:
                params += [param("source", src), param("medium", med)] + ([param("campaign", camp)] if camp else [])
            params += [param(k, v) for k, v in (extra or {}).items()]
            events.append({
                "event_date": nonlocal_t.strftime("%Y%m%d"), "event_timestamp": int(nonlocal_t.timestamp() * 1e6), "event_name": name,
                "event_params": params, "user_pseudo_id": user, "device": {"category": device}, "geo": {"country": "Egypt", "city": city},
                "collected_traffic_source": cts, "ecommerce": ecommerce, "items": items or [],
            })

        num = 0; ev("session_start")
        num = 1; ev("page_view")
        engaged = random.random() < 0.55
        if engaged:
            prod = random.choice(PRODUCTS)
            item = {"item_id": prod[0], "item_name": prod[1], "price": float(prod[2]), "quantity": 1}
            num = 2; ev("view_item", items=[item])
            if random.random() < 0.28:
                num = 3; ev("add_to_cart", items=[item])
                if random.random() < 0.55:
                    num = 4; ev("begin_checkout", items=[item])
                    if random.random() < min(0.95, pr * 18):
                        order_seq += 1
                        oid = f"NH-{order_seq}"
                        qty = 1 if random.random() < 0.85 else 2
                        size_add = random.choice([0, 0, 420, 890])
                        value = (prod[2] + size_add) * qty + 60
                        status = random.choices(["delivered", "refused", "cancelled"], [0.80, 0.15, 0.05])[0]
                        orders.append({"order_id": oid, "created_at": t.isoformat(), "total": value, "status": status,
                                       "utm_source": src, "utm_medium": med, "utm_campaign": camp, "channel": "web"})
                        if random.random() > 0.12:  # 12% never reach GA4
                            ecom = {"transaction_id": oid, "purchase_revenue": float(value)}
                            num = 5; ev("purchase", extra={"transaction_id": oid, "value": float(value), "currency": "EGP"}, ecommerce=ecom, items=[{**item, "quantity": qty}])
                            if random.random() < 0.03:  # thank-you page refreshed
                                num = 6; ev("purchase", extra={"transaction_id": oid, "value": float(value), "currency": "EGP"}, ecommerce=ecom, items=[{**item, "quantity": qty}])
    # Phone / WhatsApp orders that never touch the website
    for _ in range(random.randint(0, 3)):
        order_seq += 1
        orders.append({"order_id": f"NH-{order_seq}", "created_at": (day + timedelta(hours=random.randint(10, 21))).isoformat(), "total": random.choice([750, 950, 1170, 1440]),
                       "status": random.choices(["delivered", "refused"], [0.85, 0.15])[0], "utm_source": None, "utm_medium": None, "utm_campaign": None, "channel": "whatsapp"})

ev_file, ord_file = DATA / "events.jsonl", DATA / "orders.jsonl"
ev_file.write_text("\n".join(json.dumps(e) for e in events))
ord_file.write_text("\n".join(json.dumps(o) for o in orders))

db = DATA / "ga4.duckdb"
if db.exists():
    db.unlink()
con = duckdb.connect(str(db))
con.execute("create schema raw")
con.execute(f"""
create table raw.events as select * from read_json('{ev_file.as_posix()}', format='newline_delimited', columns={{
  event_date: 'VARCHAR', event_timestamp: 'BIGINT', event_name: 'VARCHAR',
  event_params: 'STRUCT(key VARCHAR, value STRUCT(string_value VARCHAR, int_value BIGINT, double_value DOUBLE))[]',
  user_pseudo_id: 'VARCHAR', device: 'STRUCT(category VARCHAR)', geo: 'STRUCT(country VARCHAR, city VARCHAR)',
  collected_traffic_source: 'STRUCT(manual_source VARCHAR, manual_medium VARCHAR, manual_campaign_name VARCHAR)',
  ecommerce: 'STRUCT(transaction_id VARCHAR, purchase_revenue DOUBLE)',
  items: 'STRUCT(item_id VARCHAR, item_name VARCHAR, price DOUBLE, quantity BIGINT)[]'
}})""")
con.execute(f"create table raw.shop_orders as select * from read_json('{ord_file.as_posix()}', format='newline_delimited', columns={{order_id: 'VARCHAR', created_at: 'TIMESTAMPTZ', total: 'DOUBLE', status: 'VARCHAR', utm_source: 'VARCHAR', utm_medium: 'VARCHAR', utm_campaign: 'VARCHAR', channel: 'VARCHAR'}})")
n_ev = con.execute("select count(*) from raw.events").fetchone()[0]
n_or = con.execute("select count(*) from raw.shop_orders").fetchone()[0]
n_pu = con.execute("select count(*) from raw.events where event_name='purchase'").fetchone()[0]
con.close()
ev_file.unlink(); ord_file.unlink()
print(f"raw.events: {n_ev:,} rows ({n_pu:,} purchase events) | raw.shop_orders: {n_or:,} rows")
