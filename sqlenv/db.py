"""Deterministic in-memory SQLite database builder for Text-to-SQL tasks."""

from __future__ import annotations

import random
import sqlite3

CITIES = ["Hanoi", "HCMC", "Danang", "Hue", "Haiphong"]
CATEGORIES = ["Electronics", "Books", "Home", "Clothing", "Sports"]
STATUSES = ["paid", "shipped", "cancelled"]

_SCHEMA_SQL = """CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT,
    signup_date TEXT NOT NULL
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price REAL NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE order_items (
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    PRIMARY KEY (order_id, product_id)
);"""


def schema_ddl() -> str:
    """Return the SQLite schema DDL used for prompts and database setup."""
    return _SCHEMA_SQL


def _random_date(rng: random.Random, start_year: int, end_year: int) -> str:
    year = rng.randint(start_year, end_year)
    month = rng.randint(1, 12)
    day = rng.randint(1, 28)
    return f"{year:04d}-{month:02d}-{day:02d}"


def build_db(seed: int) -> sqlite3.Connection:
    """Build and populate a deterministic in-memory SQLite database."""
    rng = random.Random(seed)
    conn = sqlite3.connect(":memory:")
    conn.executescript(_SCHEMA_SQL)

    first_names = [
        "An", "Binh", "Chi", "Dung", "Giang", "Hai", "Khanh", "Linh",
        "Minh", "Nam", "Oanh", "Phuc", "Quang", "Son", "Trang", "Uyen",
        "Viet", "Xuan", "Yen", "Tuan",
    ]
    last_names = ["Nguyen", "Tran", "Le", "Pham", "Hoang", "Vu", "Dang", "Bui"]

    # 40 customers; reserve ids 1..36 as active candidates, 37..40 with zero orders.
    # Ensure ~4-6 customers have NULL city, including at least 2 active and 1 inactive.
    null_city_ids = set(rng.sample(range(1, 37), 4)) | {37}
    customers = []
    for cid in range(1, 41):
        name = f"{rng.choice(last_names)} {rng.choice(first_names)} {cid}"
        city = None if cid in null_city_ids else rng.choice(CITIES)
        signup_date = _random_date(rng, 2021, 2023)
        customers.append((cid, name, city, signup_date))
    conn.executemany(
        "INSERT INTO customers (id, name, city, signup_date) VALUES (?, ?, ?, ?)",
        customers,
    )

    # 25 products (5 per category), unique prices within each category.
    adjectives = ["Pro", "Lite", "Classic", "Smart", "Compact"]
    products = []
    product_prices: dict[int, float] = {}
    pid = 1
    for cat in CATEGORIES:
        base_prices = rng.sample(range(15, 220), 5)
        for idx, bp in enumerate(base_prices):
            price = round(bp + rng.choice([0.0, 0.5, 0.99]), 2)
            name = f"{cat} {adjectives[idx]} {pid}"
            products.append((pid, name, cat, price))
            product_prices[pid] = price
            pid += 1
    conn.executemany(
        "INSERT INTO products (id, name, category, price) VALUES (?, ?, ?, ?)",
        products,
    )

    # Reserve 1 product per year/overall as un-ordered so anti-join tasks are non-empty.
    never_ordered = set(rng.sample(range(1, 26), 2))
    not_in_2023 = rng.choice([p for p in range(1, 26) if p not in never_ordered])
    not_in_2024 = rng.choice(
        [p for p in range(1, 26) if p not in never_ordered and p != not_in_2023]
    )

    # Ensure every active customer gets >=1 order, and some NULL-city customers get >=3.
    active_cids = list(range(1, 37))
    null_active = sorted(null_city_ids & set(active_cids))

    orders = []
    oid = 1
    # Guarantee 3-4 orders for first two NULL-city active customers
    for cid in null_active[:2]:
        for _ in range(3 + (seed % 2)):
            odate = _random_date(rng, 2023, 2024)
            status = rng.choices(STATUSES, weights=[0.55, 0.30, 0.15])[0]
            orders.append((oid, cid, odate, status))
            oid += 1

    while oid <= 200:
        cid = rng.choice(active_cids)
        odate = _random_date(rng, 2023, 2024)
        status = rng.choices(STATUSES, weights=[0.52, 0.30, 0.18])[0]
        orders.append((oid, cid, odate, status))
        oid += 1

    conn.executemany(
        "INSERT INTO orders (id, customer_id, order_date, status) VALUES (?, ?, ?, ?)",
        orders,
    )

    order_items = []
    for order_id, _cid, odate, _status in orders:
        year = int(odate[:4])
        eligible = [
            p
            for p in range(1, 26)
            if p not in never_ordered
            and not (year == 2023 and p == not_in_2023)
            and not (year == 2024 and p == not_in_2024)
        ]
        n_items = rng.randint(1, 4)
        chosen = rng.sample(eligible, n_items)
        for prod_id in chosen:
            qty = rng.randint(1, 5)
            # Slight deterministic variation in unit_price so order totals differ across seeds
            unit_price = round(product_prices[prod_id] * rng.choice([0.9, 1.0, 1.0]), 2)
            order_items.append((order_id, prod_id, qty, unit_price))

    conn.executemany(
        "INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (?, ?, ?, ?)",
        order_items,
    )
    conn.commit()
    return conn
