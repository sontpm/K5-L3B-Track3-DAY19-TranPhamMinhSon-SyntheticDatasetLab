"""Parameterized Text-to-SQL task definitions (easy, medium, hard)."""

from __future__ import annotations

from dataclasses import dataclass

from .db import CATEGORIES, CITIES


@dataclass(frozen=True)
class Task:
    id: str
    template: str
    difficulty: str
    question: str
    gold_sql: str
    ordered: bool = False


def all_tasks() -> list[Task]:
    """Return the full deterministic benchmark of 43 SQLite tasks."""
    tasks: list[Task] = []

    # 1. City order count (easy, 5 tasks)
    for city in CITIES:
        tasks.append(
            Task(
                id=f"easy_city_orders_{city.lower()}",
                template="city_order_count",
                difficulty="easy",
                question=(
                    f"Return a single column with the total number of orders "
                    f"(all statuses) placed by customers from '{city}'."
                ),
                gold_sql=(
                    "SELECT COUNT(*) "
                    "FROM orders o "
                    "JOIN customers c ON o.customer_id = c.id "
                    f"WHERE c.city = '{city}'"
                ),
                ordered=False,
            )
        )

    # 2. Category revenue excluding cancelled (medium, 5 tasks)
    for cat in CATEGORIES:
        tasks.append(
            Task(
                id=f"med_cat_rev_{cat.lower()}",
                template="category_revenue",
                difficulty="medium",
                question=(
                    f"Return a single column with the total revenue "
                    f"(SUM(quantity * unit_price), rounded to 2 decimal places) "
                    f"for products in category '{cat}' excluding 'cancelled' orders."
                ),
                gold_sql=(
                    "SELECT ROUND(COALESCE(SUM(oi.quantity * oi.unit_price), 0), 2) "
                    "FROM order_items oi "
                    "JOIN orders o ON oi.order_id = o.id "
                    "JOIN products p ON oi.product_id = p.id "
                    f"WHERE p.category = '{cat}' AND o.status != 'cancelled'"
                ),
                ordered=False,
            )
        )

    # 3. Top-N customers by non-cancelled spend (medium, 5 tasks, ordered)
    top_specs = [
        ("all", None, 3),
        ("all", None, 5),
        ("2023", 2023, 3),
        ("2024", 2024, 3),
        ("2024", 2024, 5),
    ]
    for label, year, n in top_specs:
        year_clause = (
            ""
            if year is None
            else f"AND substr(o.order_date, 1, 4) = '{year}' "
        )
        year_desc = "all years" if year is None else f"year {year}"
        tasks.append(
            Task(
                id=f"med_top_cust_{label}_n{n}",
                template="top_customers",
                difficulty="medium",
                question=(
                    f"Return id, name, and total non-cancelled spend "
                    f"(SUM(quantity * unit_price), rounded to 2 decimal places) "
                    f"for the top {n} customers in {year_desc}, ordered by total "
                    f"spend descending and then customer id ascending."
                ),
                gold_sql=(
                    "SELECT c.id, c.name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_spend "
                    "FROM customers c "
                    "JOIN orders o ON o.customer_id = c.id "
                    "JOIN order_items oi ON oi.order_id = o.id "
                    f"WHERE o.status != 'cancelled' {year_clause}"
                    "GROUP BY c.id, c.name "
                    "ORDER BY total_spend DESC, c.id ASC "
                    f"LIMIT {n}"
                ),
                ordered=True,
            )
        )

    # 4. Customers with zero orders (medium, 3 tasks)
    tasks.append(
        Task(
            id="med_no_orders_all",
            template="customers_no_orders",
            difficulty="medium",
            question="Return id and name of customers who have never placed any order.",
            gold_sql=(
                "SELECT c.id, c.name "
                "FROM customers c "
                "LEFT JOIN orders o ON o.customer_id = c.id "
                "WHERE o.id IS NULL"
            ),
            ordered=False,
        )
    )
    for year in (2023, 2024):
        tasks.append(
            Task(
                id=f"med_no_orders_{year}",
                template="customers_no_orders",
                difficulty="medium",
                question=(
                    f"Return id and name of customers who placed zero orders "
                    f"(any status) in {year}."
                ),
                gold_sql=(
                    "SELECT c.id, c.name "
                    "FROM customers c "
                    "WHERE NOT EXISTS ("
                    "SELECT 1 FROM orders o "
                    f"WHERE o.customer_id = c.id AND substr(o.order_date, 1, 4) = '{year}'"
                    ")"
                ),
                ordered=False,
            )
        )

    # 5. Average order value per city with HAVING count >= N (hard, 4 tasks)
    for min_orders in (15, 18, 20, 22):
        tasks.append(
            Task(
                id=f"hard_city_aov_min{min_orders}",
                template="city_avg_order_value",
                difficulty="hard",
                question=(
                    f"For each non-NULL city with at least {min_orders} non-cancelled orders, "
                    f"return city and the average order total (where each order's total is "
                    f"SUM(quantity * unit_price)), rounded to 2 decimal places."
                ),
                gold_sql=(
                    "WITH order_totals AS ("
                    "SELECT o.id, o.customer_id, SUM(oi.quantity * oi.unit_price) AS order_total "
                    "FROM orders o "
                    "JOIN order_items oi ON oi.order_id = o.id "
                    "WHERE o.status != 'cancelled' "
                    "GROUP BY o.id, o.customer_id"
                    ") "
                    "SELECT c.city, ROUND(AVG(ot.order_total), 2) "
                    "FROM order_totals ot "
                    "JOIN customers c ON c.id = ot.customer_id "
                    "WHERE c.city IS NOT NULL "
                    "GROUP BY c.city "
                    f"HAVING COUNT(*) >= {min_orders}"
                ),
                ordered=False,
            )
        )

    # 6. Products never ordered (hard, 4 tasks)
    tasks.append(
        Task(
            id="hard_unpurchased_all",
            template="products_never_ordered",
            difficulty="hard",
            question="Return id and name of products that have never been included in any order.",
            gold_sql=(
                "SELECT p.id, p.name "
                "FROM products p "
                "WHERE NOT EXISTS ("
                "SELECT 1 FROM order_items oi WHERE oi.product_id = p.id"
                ")"
            ),
            ordered=False,
        )
    )
    for year in (2023, 2024):
        tasks.append(
            Task(
                id=f"hard_unpurchased_{year}",
                template="products_never_ordered",
                difficulty="hard",
                question=(
                    f"Return id and name of products that were never included "
                    f"in any order placed in {year}."
                ),
                gold_sql=(
                    "SELECT p.id, p.name "
                    "FROM products p "
                    "WHERE NOT EXISTS ("
                    "SELECT 1 FROM order_items oi "
                    "JOIN orders o ON o.id = oi.order_id "
                    f"WHERE oi.product_id = p.id AND substr(o.order_date, 1, 4) = '{year}'"
                    ")"
                ),
                ordered=False,
            )
        )
    tasks.append(
        Task(
            id="hard_unpurchased_2023_non_cancel",
            template="products_never_ordered",
            difficulty="hard",
            question=(
                "Return id and name of products that had zero non-cancelled "
                "order items in 2023."
            ),
            gold_sql=(
                "SELECT p.id, p.name "
                "FROM products p "
                "WHERE NOT EXISTS ("
                "SELECT 1 FROM order_items oi "
                "JOIN orders o ON o.id = oi.order_id "
                "WHERE oi.product_id = p.id "
                "AND substr(o.order_date, 1, 4) = '2023' "
                "AND o.status != 'cancelled'"
                ")"
            ),
            ordered=False,
        )
    )

    # 7. Top revenue month in year Y (hard, 4 tasks, ordered)
    for year in (2023, 2024):
        for excl_cancel in (False, True):
            tag = "non_cancel" if excl_cancel else "all_status"
            status_clause = "AND o.status != 'cancelled' " if excl_cancel else ""
            status_desc = (
                "excluding 'cancelled' orders"
                if excl_cancel
                else "including all order statuses"
            )
            tasks.append(
                Task(
                    id=f"hard_top_month_{year}_{tag}",
                    template="top_revenue_month",
                    difficulty="hard",
                    question=(
                        f"Return the month ('YYYY-MM') and total revenue "
                        f"(SUM(quantity * unit_price), rounded to 2 decimal places) "
                        f"for the single month in {year} with the highest revenue "
                        f"({status_desc}). Break ties by month ascending."
                    ),
                    gold_sql=(
                        "SELECT substr(o.order_date, 1, 7) AS ym, "
                        "ROUND(SUM(oi.quantity * oi.unit_price), 2) AS rev "
                        "FROM orders o "
                        "JOIN order_items oi ON oi.order_id = o.id "
                        f"WHERE substr(o.order_date, 1, 4) = '{year}' {status_clause}"
                        "GROUP BY ym "
                        "ORDER BY rev DESC, ym ASC "
                        "LIMIT 1"
                    ),
                    ordered=True,
                )
            )

    # 8. Customers with NULL city and >= N orders (medium, 4 tasks)
    for min_cnt in (1, 2, 3):
        tasks.append(
            Task(
                id=f"med_null_city_min{min_cnt}",
                template="null_city_customers",
                difficulty="medium",
                question=(
                    f"Return id and name of customers whose city is NULL "
                    f"and who placed at least {min_cnt} order(s) (all statuses)."
                ),
                gold_sql=(
                    "SELECT c.id, c.name "
                    "FROM customers c "
                    "JOIN orders o ON o.customer_id = c.id "
                    "WHERE c.city IS NULL "
                    "GROUP BY c.id, c.name "
                    f"HAVING COUNT(*) >= {min_cnt}"
                ),
                ordered=False,
            )
        )
    tasks.append(
        Task(
            id="med_null_city_non_cancel_min2",
            template="null_city_customers",
            difficulty="medium",
            question=(
                "Return id and name of customers whose city is NULL "
                "and who placed at least 2 non-cancelled orders."
            ),
            gold_sql=(
                "SELECT c.id, c.name "
                "FROM customers c "
                "JOIN orders o ON o.customer_id = c.id "
                "WHERE c.city IS NULL AND o.status != 'cancelled' "
                "GROUP BY c.id, c.name "
                "HAVING COUNT(*) >= 2"
            ),
            ordered=False,
        )
    )

    # 9. Second most expensive product per category (hard, 4 tasks)
    tasks.append(
        Task(
            id="hard_second_priciest_all_cats",
            template="second_most_expensive",
            difficulty="hard",
            question=(
                "For each category, return category, id, name, and price "
                "of the second most expensive product in that category."
            ),
            gold_sql=(
                "WITH ranked AS ("
                "SELECT category, id, name, price, "
                "DENSE_RANK() OVER (PARTITION BY category ORDER BY price DESC, id ASC) AS rk "
                "FROM products"
                ") "
                "SELECT category, id, name, price "
                "FROM ranked WHERE rk = 2"
            ),
            ordered=False,
        )
    )
    for cat in ("Electronics", "Books", "Home"):
        tasks.append(
            Task(
                id=f"hard_second_priciest_{cat.lower()}",
                template="second_most_expensive",
                difficulty="hard",
                question=(
                    f"Return id, name, and price of the second most expensive "
                    f"product in category '{cat}'."
                ),
                gold_sql=(
                    "SELECT id, name, price "
                    "FROM products "
                    f"WHERE category = '{cat}' "
                    "ORDER BY price DESC, id ASC "
                    "LIMIT 1 OFFSET 1"
                ),
                ordered=True,
            )
        )

    # 10. Cancelled order percentage per city (hard, 5 tasks)
    tasks.append(
        Task(
            id="hard_cancel_pct_all",
            template="city_cancelled_pct",
            difficulty="hard",
            question=(
                "For each non-NULL city, return city and the percentage (0 to 100, "
                "rounded to 2 decimal places) of orders placed by customers in that city "
                "that have status 'cancelled'."
            ),
            gold_sql=(
                "SELECT c.city, "
                "ROUND(100.0 * SUM(CASE WHEN o.status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2) "
                "FROM orders o "
                "JOIN customers c ON c.id = o.customer_id "
                "WHERE c.city IS NOT NULL "
                "GROUP BY c.city"
            ),
            ordered=False,
        )
    )
    for year in (2023, 2024):
        tasks.append(
            Task(
                id=f"hard_cancel_pct_{year}",
                template="city_cancelled_pct",
                difficulty="hard",
                question=(
                    f"For each non-NULL city, return city and the percentage (0 to 100, "
                    f"rounded to 2 decimal places) of orders in {year} placed by customers "
                    f"in that city that have status 'cancelled'."
                ),
                gold_sql=(
                    "SELECT c.city, "
                    "ROUND(100.0 * SUM(CASE WHEN o.status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2) "
                    "FROM orders o "
                    "JOIN customers c ON c.id = o.customer_id "
                    f"WHERE c.city IS NOT NULL AND substr(o.order_date, 1, 4) = '{year}' "
                    "GROUP BY c.city"
                ),
                ordered=False,
            )
        )
    tasks.append(
        Task(
            id="hard_cancel_pct_min20",
            template="city_cancelled_pct",
            difficulty="hard",
            question=(
                "For each non-NULL city with at least 20 total orders, return city and "
                "the percentage (0 to 100, rounded to 2 decimal places) of orders with "
                "status 'cancelled'."
            ),
            gold_sql=(
                "SELECT c.city, "
                "ROUND(100.0 * SUM(CASE WHEN o.status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2) "
                "FROM orders o "
                "JOIN customers c ON c.id = o.customer_id "
                "WHERE c.city IS NOT NULL "
                "GROUP BY c.city "
                "HAVING COUNT(*) >= 20"
            ),
            ordered=False,
        )
    )
    tasks.append(
        Task(
            id="hard_cancel_pct_top3",
            template="city_cancelled_pct",
            difficulty="hard",
            question=(
                "Return city and cancelled-order percentage (0 to 100, rounded to 2 decimal places) "
                "for the top 3 non-NULL cities with the highest cancellation rate, "
                "ordered by percentage descending then city ascending."
            ),
            gold_sql=(
                "SELECT c.city, "
                "ROUND(100.0 * SUM(CASE WHEN o.status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct "
                "FROM orders o "
                "JOIN customers c ON c.id = o.customer_id "
                "WHERE c.city IS NOT NULL "
                "GROUP BY c.city "
                "ORDER BY pct DESC, c.city ASC "
                "LIMIT 3"
            ),
            ordered=True,
        )
    )

    return tasks
