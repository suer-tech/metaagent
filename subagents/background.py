"""s08 — Background task execution with notification queue."""

from __future__ import annotations
import subprocess
import threading
import uuid


class BackgroundManager:
    MAX_TIMEOUT = 300
    MAX_OUTPUT = 50000

    def __init__(self, max_workers: int = 4):
        self.max_workers = max_workers
        self._tasks: dict[str, dict] = {}
        self._notification_queue: list[dict] = []
        self._lock = threading.Lock()
        self._active_count = 0

    def run(self, command: str, cwd: str | None = None) -> str:
        with self._lock:
            if self._active_count >= self.max_workers:
                return "Error: Max background workers reached"
            self._active_count += 1

        task_id = str(uuid.uuid4())[:8]
        self._tasks[task_id] = {"status": "running", "command": command}
        thread = threading.Thread(
            target=self._execute, args=(task_id, command, cwd), daemon=True
        )
        thread.start()
        return f"Background task {task_id} started"

    def _execute(self, task_id: str, command: str, cwd: str | None = None) -> None:
        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=self.MAX_TIMEOUT,
            )
            output = (result.stdout + result.stderr).strip()
            if len(output) > self.MAX_OUTPUT:
                output = output[: self.MAX_OUTPUT] + "\n... (truncated)"
        except subprocess.TimeoutExpired:
            output = f"Error: Timeout ({self.MAX_TIMEOUT}s)"
        except Exception as e:
            output = f"Error: {e}"

        self._tasks[task_id]["status"] = "completed"
        with self._lock:
            self._notification_queue.append(
                {
                    "task_id": task_id,
                    "result": output[:500],
                }
            )
            self._active_count -= 1

    def drain_notifications(self) -> str:
        with self._lock:
            if not self._notification_queue:
                return ""
            msgs = self._notification_queue[:]
            self._notification_queue.clear()
        formatted = "\n".join(f"[bg:{n['task_id']}] {n['result']}" for n in msgs)
        return f"<background-results>\n{formatted}\n</background-results>"

    def check(self, task_id: str) -> str:
        task = self._tasks.get(task_id)
        if not task:
            return f"Task {task_id} not found"
        return f"Task {task_id}: {task['status']}"
