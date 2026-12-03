"""Generate raw LLM candidate SQL completions and save them incrementally."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlenv.env import SQLEnv
from sqlenv.llm import chat_completion, resolve_llm_config
from sqlenv.tasks import all_tasks

SYSTEM_PROMPT = (
    "You are an SQLite expert. Answer with exactly one SQLite query "
    "inside a ```sql code block."
)


def _load_existing_keys(path: Path) -> set[tuple[str, int]]:
    if not path.is_file():
        return set()
    done: set[tuple[str, int]] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            done.add((str(obj["task_id"]), int(obj["sample_idx"])))
        except (json.JSONDecodeError, KeyError, ValueError):
            continue
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Text-to-SQL rollouts via LLM API.")
    parser.add_argument("--k", type=int, default=4, help="Samples per task (default: 4)")
    parser.add_argument("--temperature", type=float, default=0.8, help="Sampling temperature")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of tasks (0 = all)")
    parser.add_argument("--sleep", type=float, default=4.0, help="Seconds to sleep between calls")
    parser.add_argument(
        "--out",
        type=str,
        default="data/raw_generations.jsonl",
        help="Output JSONL path",
    )
    args = parser.parse_args()

    config = resolve_llm_config(".env")
    tasks = all_tasks()
    if args.limit > 0:
        tasks = tasks[: args.limit]

    env = SQLEnv(tasks)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    existing = _load_existing_keys(out_path)

    total_calls = len(tasks) * args.k
    skipped = 0
    succeeded = 0
    errored = 0

    print(
        f"Model={config.model} | tasks={len(tasks)} | k={args.k} | "
        f"temp={args.temperature} | already_saved={len(existing)}"
    )

    with out_path.open("a", encoding="utf-8") as fh:
        idx_global = 0
        for task in tasks:
            obs = env.reset(task.id)
            user_prompt = (
                f"Database schema (SQLite):\n```sql\n{obs['schema']}\n```\n\n"
                f"Question:\n{obs['question']}\n\n"
                "Write a single SQLite SELECT (or WITH ... SELECT) query inside one ```sql code block."
            )
            for sample_idx in range(args.k):
                idx_global += 1
                if (task.id, sample_idx) in existing:
                    skipped += 1
                    continue

                record: dict[str, object] = {
                    "task_id": task.id,
                    "sample_idx": sample_idx,
                    "model": config.model,
                    "temperature": args.temperature,
                    "prompt": user_prompt,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                try:
                    output = chat_completion(
                        config=config,
                        system_prompt=SYSTEM_PROMPT,
                        user_prompt=user_prompt,
                        temperature=args.temperature,
                    )
                    record["output"] = output
                    succeeded += 1
                    status = "OK"
                except Exception as exc:
                    record["output"] = ""
                    record["error"] = str(exc)
                    errored += 1
                    status = f"ERR({str(exc)[:60]})"

                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                fh.flush()
                print(
                    f"[{idx_global}/{total_calls}] {task.id} #{sample_idx} -> {status}",
                    flush=True,
                )

                if args.sleep > 0 and idx_global < total_calls:
                    time.sleep(args.sleep)

    print(f"Done. succeeded={succeeded}, errored={errored}, skipped={skipped}, file={out_path}")


if __name__ == "__main__":
    main()
