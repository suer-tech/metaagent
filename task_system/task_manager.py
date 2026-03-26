"""s03 + s07 — Task management: TodoManager (flat) and TaskManager (DAG)."""

from __future__ import annotations
import json
from pathlib import Path
from typing import Optional


class TodoManager:
    """s03 — Simple checklist with nag reminders."""

    def __init__(self):
        self.items: list[dict] = []
        self._rounds_since_update = 0

    def update(self, items: list[dict]) -> str:
        validated = []
        in_progress_count = 0
        for item in items:
            status = item.get("status", "pending")
            if status == "in_progress":
                in_progress_count += 1
            validated.append(
                {
                    "id": item.get("id", len(validated) + 1),
                    "text": item.get("text", item.get("content", "")),
                    "status": status,
                }
            )
        if in_progress_count > 1:
            raise ValueError("Only one task can be in_progress at a time")
        self.items = validated
        self._rounds_since_update = 0
        return self.render()

    def render(self) -> str:
        if not self.items:
            return "No tasks."
        lines = []
        for item in self.items:
            icon = {"pending": "[ ]", "in_progress": "[>]", "completed": "[x]"}.get(
                item["status"], "[ ]"
            )
            lines.append(f"  {icon} {item['id']}. {item['text']}")
        return "\n".join(lines)

    def check_nag(self) -> str | None:
        self._rounds_since_update += 1
        if self._rounds_since_update >= 3:
            return "<reminder>Update your todos.</reminder>"
        return None

    def get_current(self) -> list[dict]:
        return self.items

    def mark_complete(self, task_id: int) -> str:
        for item in self.items:
            if item["id"] == task_id:
                item["status"] = "completed"
                return self.render()
        return f"Task {task_id} not found"


class TaskStore:
    """s07 — JSON file-based task storage."""

    def __init__(self, tasks_dir: Path):
        self.dir = Path(tasks_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._next_id = self._max_id() + 1

    def _max_id(self) -> int:
        max_id = 0
        for f in self.dir.glob("task_*.json"):
            try:
                task = json.loads(f.read_text())
                max_id = max(max_id, task.get("id", 0))
            except (json.JSONDecodeError, KeyError):
                continue
        return max_id

    def save(self, task: dict) -> None:
        path = self.dir / f"task_{task['id']}.json"
        path.write_text(json.dumps(task, indent=2, ensure_ascii=False))

    def load(self, task_id: int) -> dict:
        path = self.dir / f"task_{task_id}.json"
        if not path.exists():
            raise FileNotFoundError(f"Task {task_id} not found")
        return json.loads(path.read_text())

    def list_all(self) -> list[dict]:
        tasks = []
        for f in sorted(self.dir.glob("task_*.json")):
            try:
                tasks.append(json.loads(f.read_text()))
            except json.JSONDecodeError:
                continue
        return tasks

    def find_unclaimed(self) -> list[dict]:
        return [
            t
            for t in self.list_all()
            if t.get("status") == "pending"
            and not t.get("owner")
            and not t.get("blockedBy")
        ]

    def find_ready(self) -> list[dict]:
        return [
            t
            for t in self.list_all()
            if t.get("status") == "pending" and not t.get("blockedBy")
        ]

    def clear_dependency(self, completed_id: int) -> None:
        for f in self.dir.glob("task_*.json"):
            try:
                task = json.loads(f.read_text())
                if completed_id in task.get("blockedBy", []):
                    task["blockedBy"].remove(completed_id)
                    self.save(task)
            except (json.JSONDecodeError, KeyError):
                continue

    def get_next_id(self) -> int:
        nid = self._next_id
        self._next_id += 1
        return nid


class TaskManager:
    """s07 — DAG task manager built on TaskStore."""

    def __init__(self, store: TaskStore):
        self.store = store

    def create(
        self,
        subject: str,
        description: str = "",
        blocked_by: list[int] | None = None,
        blocks: list[int] | None = None,
    ) -> dict:
        task = {
            "id": self.store.get_next_id(),
            "subject": subject,
            "description": description,
            "status": "pending",
            "blockedBy": blocked_by or [],
            "blocks": blocks or [],
            "owner": "",
            "worktree": "",
        }
        self.store.save(task)
        return task

    def update(self, task_id: int, status: str | None = None, **kwargs) -> dict:
        task = self.store.load(task_id)
        if status:
            task["status"] = status
            if status == "completed":
                self.store.clear_dependency(task_id)
        for key, value in kwargs.items():
            if key in task:
                task[key] = value
        self.store.save(task)
        return task

    def get(self, task_id: int) -> dict:
        return self.store.load(task_id)

    def list_all(self) -> str:
        tasks = self.store.list_all()
        if not tasks:
            return "No tasks."
        lines = []
        for t in tasks:
            icon = {"pending": "[ ]", "in_progress": "[>]", "completed": "[x]"}.get(
                t["status"], "[ ]"
            )
            blocked = f" (blocked by: {t['blockedBy']})" if t.get("blockedBy") else ""
            owner = f" @{t['owner']}" if t.get("owner") else ""
            lines.append(f"  {icon} #{t['id']}: {t['subject']}{blocked}{owner}")
        return "\n".join(lines)

    def assign(self, task_id: int, owner: str) -> dict:
        return self.update(task_id, owner=owner)

    def claim(self, task_id: int, owner: str) -> dict:
        task = self.store.load(task_id)
        if task.get("owner"):
            raise ValueError(f"Task {task_id} already claimed by {task['owner']}")
        return self.update(task_id, status="in_progress", owner=owner)

    def get_ready_tasks(self) -> list[dict]:
        return self.store.find_ready()

    def list_json(self) -> list[dict]:
        return self.store.list_all()
