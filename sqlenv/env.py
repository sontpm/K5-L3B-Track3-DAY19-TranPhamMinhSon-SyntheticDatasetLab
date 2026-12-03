"""Single-step RL-style environment wrapper for Text-to-SQL tasks."""

from __future__ import annotations

from typing import Any

from .db import schema_ddl
from .tasks import Task, all_tasks
from .verifier import verify


class SQLEnv:
    """Environment exposing reset(task_id) and step(action_text) for SQLite tasks."""

    def __init__(self, tasks: list[Task] | None = None) -> None:
        self.tasks = tasks if tasks is not None else all_tasks()
        self._by_id = {t.id: t for t in self.tasks}
        self._current_task: Task | None = None
        self._done: bool = True

    def reset(self, task_id: str) -> dict[str, Any]:
        """Reset environment to a specific task and return initial observation."""
        if task_id not in self._by_id:
            raise KeyError(f"Unknown task_id: {task_id}")
        self._current_task = self._by_id[task_id]
        self._done = False
        return {
            "task_id": self._current_task.id,
            "difficulty": self._current_task.difficulty,
            "schema": schema_ddl(),
            "question": self._current_task.question,
        }

    def step(
        self, action_text: str
    ) -> tuple[dict[str, Any], int, bool, dict[str, Any]]:
        """Execute one SQL candidate string and verify it."""
        if self._current_task is None or self._done:
            raise RuntimeError("Call reset(task_id) before calling step().")

        res = verify(action_text, self._current_task, mode="v2")
        self._done = True
        reward = 1 if res.passed else 0
        obs = {
            "task_id": self._current_task.id,
            "schema": schema_ddl(),
            "question": self._current_task.question,
        }
        info = {
            "passed": res.passed,
            "reason": res.reason,
            "detail": res.detail,
        }
        return obs, reward, True, info
