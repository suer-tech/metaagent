"""s12 — Worktree isolation via git worktrees."""

from __future__ import annotations
import json
import subprocess
import time
from pathlib import Path

from task_system.task_manager import TaskManager


class WorktreeManager:
    def __init__(self, repo_dir: Path, task_manager: TaskManager):
        self.repo_dir = Path(repo_dir)
        self.task_manager = task_manager
        self.worktrees_dir = self.repo_dir / ".worktrees"
        self.worktrees_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.worktrees_dir / "index.json"
        self.events_path = self.worktrees_dir / "events.jsonl"

    def _load_index(self) -> list[dict]:
        if self.index_path.exists():
            try:
                return json.loads(self.index_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return []
        return []

    def _save_index(self, index: list[dict]) -> None:
        self.index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False))

    def _run_git(self, args: list[str]) -> str:
        result = subprocess.run(
            ["git"] + args,
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Git error: {result.stderr.strip()}")
        return result.stdout.strip()

    def _emit_event(self, event: str, data: dict) -> None:
        entry = {"event": event, "ts": time.time(), **data}
        with open(self.events_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def create(self, name: str, task_id: int | None = None) -> dict:
        branch_name = f"wt/{name}"
        wt_path = self.worktrees_dir / name

        self._emit_event("worktree.create.before", {"name": name, "task_id": task_id})
        try:
            self._run_git(["worktree", "add", "-b", branch_name, str(wt_path), "HEAD"])
        except RuntimeError as e:
            self._emit_event("worktree.create.failed", {"name": name, "error": str(e)})
            raise

        index = self._load_index()
        entry = {
            "name": name,
            "branch": branch_name,
            "path": str(wt_path),
            "task_id": task_id,
        }
        index.append(entry)
        self._save_index(index)

        if task_id is not None:
            self._bind_worktree(task_id, name)

        self._emit_event("worktree.create.after", {"name": name, "task_id": task_id})
        return entry

    def remove(self, name: str, complete_task: bool = False) -> None:
        index = self._load_index()
        wt = next((w for w in index if w["name"] == name), None)
        if not wt:
            raise ValueError(f"Worktree '{name}' not found")

        self._emit_event("worktree.remove.before", {"name": name})
        try:
            self._run_git(["worktree", "remove", wt["path"], "--force"])
        except RuntimeError:
            pass

        index = [w for w in index if w["name"] != name]
        self._save_index(index)

        if complete_task and wt.get("task_id") is not None:
            self.task_manager.update(wt["task_id"], status="completed")
            self._emit_event("task.completed", {"task_id": wt["task_id"]})

        self._emit_event("worktree.remove.after", {"name": name})

    def keep(self, name: str) -> None:
        self._emit_event("worktree.keep", {"name": name})

    def list_all(self) -> list[dict]:
        return self._load_index()

    def status(self, name: str) -> dict:
        index = self._load_index()
        wt = next((w for w in index if w["name"] == name), None)
        if not wt:
            return {"error": f"Worktree '{name}' not found"}
        return wt

    def run_in_worktree(self, name: str, command: str) -> str:
        index = self._load_index()
        wt = next((w for w in index if w["name"] == name), None)
        if not wt:
            return f"Error: Worktree '{name}' not found"
        result = subprocess.run(
            command,
            shell=True,
            cwd=wt["path"],
            capture_output=True,
            text=True,
            timeout=300,
        )
        return (result.stdout + result.stderr).strip()[:50000]

    def _bind_worktree(self, task_id: int, worktree_name: str) -> None:
        self.task_manager.update(task_id, status="in_progress")
        task = self.task_manager.get(task_id)
        task["worktree"] = worktree_name
        self.task_manager.store.save(task)
