"""Offline deterministic grader for raw Text-to-SQL generations."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sqlenv.db import schema_ddl
from sqlenv.env import SQLEnv
from sqlenv.tasks import all_tasks
from sqlenv.verifier import extract_sql


def _normalize_sql_key(sql: str) -> str:
    collapsed = re.sub(r"\s+", " ", sql.strip()).rstrip(";").strip()
    return collapsed.lower()


def main() -> None:
    parser = argparse.ArgumentParser(description="Grade raw generations offline using verifier v2.")
    parser.add_argument("--raw", type=str, default="data/raw_generations.jsonl")
    parser.add_argument("--dataset", type=str, default="data/dataset.jsonl")
    parser.add_argument("--rejected", type=str, default="data/rejected.jsonl")
    parser.add_argument("--stats", type=str, default="results/stats.json")
    args = parser.parse_args()

    raw_path = Path(args.raw)
    if not raw_path.is_file():
        raise FileNotFoundError(f"Raw generations file not found: {raw_path}")

    tasks = all_tasks()
    task_map = {t.id: t for t in tasks}
    env = SQLEnv(tasks)
    ddl = schema_ddl()

    dataset_rows: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []

    seen_sql_per_task: dict[str, set[str]] = defaultdict(set)
    reason_counts: Counter[str] = Counter()
    diff_totals: Counter[str] = Counter()
    diff_passed: Counter[str] = Counter()
    task_pass_fail: dict[str, list[bool]] = defaultdict(list)

    total_lines = 0
    api_errors = 0
    passed_before_dedupe = 0
    models_seen: Counter[str] = Counter()
    temps_seen: set[Any] = set()

    for line in raw_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        total_lines += 1
        rec = json.loads(line)
        tid = rec["task_id"]
        if tid not in task_map:
            continue
        task = task_map[tid]
        models_seen[str(rec.get("model", ""))] += 1
        if "temperature" in rec:
            temps_seen.add(rec["temperature"])

        if rec.get("error"):
            api_errors += 1
            reason_counts["API_ERROR"] += 1
            rejected_rows.append(
                {
                    "task_id": tid,
                    "sample_idx": rec.get("sample_idx"),
                    "difficulty": task.difficulty,
                    "reason": "API_ERROR",
                    "detail": str(rec["error"]),
                    "output": rec.get("output", ""),
                    "model": rec.get("model", ""),
                }
            )
            continue

        output = str(rec.get("output", ""))
        env.reset(tid)
        _obs, reward, _done, info = env.step(output)
        diff_totals[task.difficulty] += 1
        task_pass_fail[tid].append(bool(reward == 1))

        if reward == 1:
            passed_before_dedupe += 1
            diff_passed[task.difficulty] += 1
            sql, _ = extract_sql(output)
            assert sql is not None
            norm_key = _normalize_sql_key(sql)
            if norm_key in seen_sql_per_task[tid]:
                reason_counts["DUPLICATE"] += 1
                rejected_rows.append(
                    {
                        "task_id": tid,
                        "sample_idx": rec.get("sample_idx"),
                        "difficulty": task.difficulty,
                        "reason": "DUPLICATE",
                        "detail": "Duplicate normalized SQL for this task",
                        "output": output,
                        "model": rec.get("model", ""),
                    }
                )
            else:
                seen_sql_per_task[tid].add(norm_key)
                dataset_rows.append(
                    {
                        "task_id": tid,
                        "difficulty": task.difficulty,
                        "question": task.question,
                        "schema": ddl,
                        "sql": sql,
                        "model": rec.get("model", ""),
                    }
                )
        else:
            reason = str(info["reason"])
            reason_counts[reason] += 1
            rejected_rows.append(
                {
                    "task_id": tid,
                    "sample_idx": rec.get("sample_idx"),
                    "difficulty": task.difficulty,
                    "reason": reason,
                    "detail": str(info["detail"]),
                    "output": output,
                    "model": rec.get("model", ""),
                }
            )

    evaluated = total_lines - api_errors
    overall_pass_rate = round(passed_before_dedupe / evaluated, 4) if evaluated > 0 else 0.0

    pass_rate_by_difficulty: dict[str, dict[str, Any]] = {}
    for diff in ("easy", "medium", "hard"):
        tot = diff_totals[diff]
        pas = diff_passed[diff]
        pass_rate_by_difficulty[diff] = {
            "evaluated": tot,
            "passed": pas,
            "pass_rate": round(pas / tot, 4) if tot > 0 else 0.0,
        }

    per_task: dict[str, dict[str, Any]] = {}
    mixed_tasks = 0
    always_pass_tasks = 0
    always_fail_tasks = 0
    for tid, outcomes in sorted(task_pass_fail.items()):
        n = len(outcomes)
        p = sum(1 for x in outcomes if x)
        has_pass = p > 0
        has_fail = p < n
        if has_pass and has_fail:
            mixed_tasks += 1
        elif has_pass:
            always_pass_tasks += 1
        else:
            always_fail_tasks += 1
        per_task[tid] = {
            "evaluated": n,
            "passed": p,
            "pass_rate": round(p / n, 4) if n > 0 else 0.0,
            "mixed": has_pass and has_fail,
        }

    n_eval_tasks = len(task_pass_fail)
    stats = {
        "total_tasks_in_benchmark": len(tasks),
        "tasks_evaluated": n_eval_tasks,
        "models": dict(models_seen),
        "temperatures": sorted(temps_seen),
        "total_generated": total_lines,
        "api_errors": api_errors,
        "evaluated": evaluated,
        "passed_before_dedupe": passed_before_dedupe,
        "kept_after_dedupe": len(dataset_rows),
        "rejected_total": len(rejected_rows),
        "pass_rate_overall": overall_pass_rate,
        "pass_rate_by_difficulty": pass_rate_by_difficulty,
        "rejected_by_reason": dict(sorted(reason_counts.items())),
        "tasks_mixed_pass_and_fail": mixed_tasks,
        "tasks_always_pass": always_pass_tasks,
        "tasks_always_fail": always_fail_tasks,
        "fraction_tasks_mixed": round(mixed_tasks / n_eval_tasks, 4) if n_eval_tasks > 0 else 0.0,
        "per_task": per_task,
    }

    for p_str, rows in ((args.dataset, dataset_rows), (args.rejected, rejected_rows)):
        p = Path(p_str)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else ""),
            encoding="utf-8",
        )

    stats_path = Path(args.stats)
    stats_path.parent.mkdir(parents=True, exist_ok=True)
    stats_path.write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== Grading Summary ===")
    print(f"Total lines: {total_lines} (API errors: {api_errors}, Evaluated: {evaluated})")
    print(f"Passed (before dedupe): {passed_before_dedupe} ({overall_pass_rate:.2%})")
    print(f"Kept after dedupe: {len(dataset_rows)}")
    print(f"Rejected total: {len(rejected_rows)} -> {dict(sorted(reason_counts.items()))}")
    print(f"By difficulty: {pass_rate_by_difficulty}")
    print(
        f"Task mix: mixed={mixed_tasks}/{n_eval_tasks} ({stats['fraction_tasks_mixed']:.2%}), "
        f"always_pass={always_pass_tasks}, always_fail={always_fail_tasks}"
    )


if __name__ == "__main__":
    main()
