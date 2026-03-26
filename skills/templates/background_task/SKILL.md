---
name: background_task
description: Background task execution with notification queue
---
# Background Task Pattern

## Architecture
- Main agent loop stays single-threaded
- Slow operations run in daemon threads
- Results collected in notification queue
- Queue drained before each LLM call

## Implementation
```python
import threading
import subprocess
import uuid

class BackgroundManager:
    def __init__(self):
        self.notification_queue = []
        self.lock = threading.Lock()

    def run(self, command: str) -> str:
        task_id = str(uuid.uuid4())[:8]
        thread = threading.Thread(target=self._execute, args=(task_id, command), daemon=True)
        thread.start()
        return f"Background task {task_id} started"

    def _execute(self, task_id: str, command: str):
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=300)
        output = (result.stdout + result.stderr).strip()[:50000]
        with self.lock:
            self.notification_queue.append({"task_id": task_id, "result": output[:500]})

    def drain_notifications(self) -> str:
        with self.lock:
            if not self.notification_queue:
                return ""
            msgs = self.notification_queue[:]
            self.notification_queue.clear()
        formatted = "\n".join(f"[bg:{n['task_id']}] {n['result']}" for n in msgs)
        return f"<background-results>\n{formatted}\n</background-results>"
```

## Integration
- Call `drain_notifications()` before each LLM call
- Inject results as a user message if non-empty
- Max 300s timeout per background task
