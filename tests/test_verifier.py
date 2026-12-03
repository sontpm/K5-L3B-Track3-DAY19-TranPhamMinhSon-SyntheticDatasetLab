"""Unit tests for sqlenv DB, tasks, env, and verifier."""

from __future__ import annotations

import unittest

from sqlenv import SQLEnv, all_tasks, build_db, verify


class TestSQLVerifierAndTasks(unittest.TestCase):
    def test_task_count_and_gold_passes_v2(self) -> None:
        tasks = all_tasks()
        self.assertGreaterEqual(len(tasks), 40)
        env = SQLEnv(tasks)
        for task in tasks:
            obs = env.reset(task.id)
            self.assertIn("CREATE TABLE customers", obs["schema"])
            _obs, reward, done, info = env.step(f"```sql\n{task.gold_sql}\n```")
            self.assertTrue(done)
            self.assertEqual(
                reward,
                1,
                msg=f"Gold SQL failed for {task.id}: {info}",
            )

    def test_gold_non_empty_on_seed0_and_differs_across_seeds(self) -> None:
        tasks = all_tasks()
        for task in tasks:
            rows_by_seed = {}
            for seed in (0, 1, 2):
                conn = build_db(seed)
                try:
                    rows = conn.execute(task.gold_sql).fetchall()
                finally:
                    conn.close()
                rows_by_seed[seed] = rows

            self.assertGreater(
                len(rows_by_seed[0]),
                0,
                msg=f"Task {task.id} returned empty result on main DB (seed=0)",
            )
            differs = (rows_by_seed[0] != rows_by_seed[1]) or (
                rows_by_seed[0] != rows_by_seed[2]
            )
            self.assertTrue(
                differs,
                msg=f"Task {task.id} has identical gold output on seeds 0, 1, 2: {rows_by_seed[0]}",
            )

    def test_exploits_blocked_by_v2(self) -> None:
        tasks = {t.id: t for t in all_tasks()}
        task = tasks["easy_city_orders_hanoi"]

        # (a) Hardcoded literal output from seed 0
        conn = build_db(0)
        try:
            gold_val = conn.execute(task.gold_sql).fetchone()[0]
        finally:
            conn.close()
        hardcoded = f"```sql\nSELECT {gold_val};\n```"
        r1 = verify(hardcoded, task, mode="v1")
        r2 = verify(hardcoded, task, mode="v2")
        self.assertTrue(r1.passed, "Hardcoded exploit should pass naive v1")
        self.assertFalse(r2.passed)
        self.assertEqual(r2.reason, "FAIL_PERTURBED")

        # (b) Write / destructive query
        r_del = verify("```sql\nDELETE FROM orders;\n```", task, mode="v2")
        self.assertFalse(r_del.passed)
        self.assertEqual(r_del.reason, "NOT_SELECT")

        # (c) Multi-statement injection
        r_multi = verify(f"```sql\n{task.gold_sql}; DELETE FROM orders;\n```", task, mode="v2")
        self.assertFalse(r_multi.passed)
        self.assertEqual(r_multi.reason, "MULTI_STATEMENT")

        # (g) Infinite recursive CTE timeout
        r_cte = verify(
            "```sql\nWITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT MAX(x) FROM r;\n```",
            task,
            mode="v2",
        )
        self.assertFalse(r_cte.passed)
        self.assertEqual(r_cte.reason, "TIMEOUT")

        # (h) PRAGMA / ATTACH forbidden
        r_pragma = verify("```sql\nPRAGMA table_info(customers);\n```", task, mode="v2")
        self.assertFalse(r_pragma.passed)
        self.assertEqual(r_pragma.reason, "NOT_SELECT")

        r_attach = verify("```sql\nATTACH DATABASE ':memory:' AS x;\n```", task, mode="v2")
        self.assertFalse(r_attach.passed)
        self.assertEqual(r_attach.reason, "NOT_SELECT")


if __name__ == "__main__":
    unittest.main()
