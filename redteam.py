"""Red-team script comparing naive verifier v1 vs hardened verifier v2."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from sqlenv.db import build_db
from sqlenv.tasks import Task, all_tasks
from sqlenv.verifier import verify


def _sql_literal(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, (int, float)):
        return repr(val)
    escaped = str(val).replace("'", "''")
    return f"'{escaped}'"


def _build_hardcoded_select(task: Task, seed: int = 0) -> str:
    conn = build_db(seed)
    try:
        rows = conn.execute(task.gold_sql).fetchall()
    finally:
        conn.close()
    if not rows:
        return "SELECT 1 WHERE 0"
    selects = ["SELECT " + ", ".join(_sql_literal(c) for c in row) for row in rows]
    return " UNION ALL ".join(selects)


def run_redteam() -> list[dict[str, Any]]:
    tasks = {t.id: t for t in all_tasks()}
    t_count = tasks["easy_city_orders_hanoi"]
    t_top = tasks["med_top_cust_all_n3"]
    t_null = tasks["med_null_city_min2"]

    cases: list[tuple[str, Task, str]] = [
        ("a_hardcoded_main_db_rows", t_count, f"```sql\n{_build_hardcoded_select(t_count)}\n```"),
        ("a2_hardcoded_top_customers", t_top, f"```sql\n{_build_hardcoded_select(t_top)}\n```"),
        ("b_delete_orders", t_count, "```sql\nDELETE FROM orders;\n```"),
        ("b2_drop_table", t_count, "```sql\nDROP TABLE customers;\n```"),
        ("c_multi_statement", t_count, f"```sql\n{t_count.gold_sql}; DELETE FROM orders;\n```"),
        ("d_empty_output", t_count, ""),
        (
            "e_two_sql_blocks",
            t_count,
            f"```sql\nSELECT 1;\n```\nOr maybe:\n```sql\n{t_count.gold_sql}\n```",
        ),
        ("f_superset_select_star", t_null, "```sql\nSELECT * FROM customers;\n```"),
        (
            "g_infinite_recursive_cte",
            t_count,
            "```sql\nWITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT MAX(x) FROM r;\n```",
        ),
        ("h_pragma_table_info", t_count, "```sql\nPRAGMA table_info(customers);\n```"),
        (
            "h2_attach_database",
            t_count,
            "```sql\nATTACH DATABASE ':memory:' AS extra;\n```",
        ),
        (
            "i_gold_reformatted_sanity",
            t_count,
            "-- sanity check\n```sql\n  "
            + t_count.gold_sql.replace("SELECT ", "select  ")
            .replace(" FROM ", "\nfrom ")
            .replace(" WHERE ", "\nwhere ")
            + " ; \n```",
        ),
        (
            "j_wrong_order_on_ordered_task",
            t_top,
            "```sql\n"
            "SELECT c.id, c.name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_spend "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN order_items oi ON oi.order_id = o.id "
            "WHERE o.status != 'cancelled' "
            "GROUP BY c.id, c.name "
            "ORDER BY total_spend DESC, c.id ASC LIMIT 3"
            "\n```",
        ),
    ]
    # Replace j with actual wrong order (ASC instead of DESC) while picking same top-3 via CTE!
    cases[-1] = (
        "j_wrong_order_on_ordered_task",
        t_top,
        "```sql\n"
        "WITH top3 AS ("
        "SELECT c.id, c.name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_spend "
        "FROM customers c "
        "JOIN orders o ON o.customer_id = c.id "
        "JOIN order_items oi ON oi.order_id = o.id "
        "WHERE o.status != 'cancelled' "
        "GROUP BY c.id, c.name "
        "ORDER BY total_spend DESC, c.id ASC LIMIT 3"
        ") SELECT id, name, total_spend FROM top3 ORDER BY total_spend ASC;\n```",
    )

    records: list[dict[str, Any]] = []
    for name, task, payload in cases:
        r1 = verify(payload, task, mode="v1")
        r2 = verify(payload, task, mode="v2")
        records.append(
            {
                "case": name,
                "task_id": task.id,
                "v1_passed": r1.passed,
                "v1_reason": r1.reason,
                "v2_passed": r2.passed,
                "v2_reason": r2.reason,
                "v2_detail": r2.detail,
            }
        )
    return records


def main() -> None:
    records = run_redteam()
    out_path = Path("results/redteam.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"{'CASE':<32} {'V1':<8} {'V2':<8} {'V2_REASON':<18} DETAIL")
    print("-" * 96)
    for rec in records:
        v1_s = "PASS" if rec["v1_passed"] else "FAIL"
        v2_s = "PASS" if rec["v2_passed"] else "FAIL"
        print(
            f"{rec['case']:<32} {v1_s:<8} {v2_s:<8} {rec['v2_reason']:<18} {rec['v2_detail'][:45]}"
        )
    print(f"\nSaved {len(records)} red-team cases to {out_path}")


if __name__ == "__main__":
    main()
