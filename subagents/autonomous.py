"""s11 — Autonomous agents with idle polling and auto-claim."""

from __future__ import annotations
import threading
import time
from pathlib import Path

from core.llm_provider import BaseLLMProvider
from core.tool_registry import ToolRegistry
from task_system.task_manager import TaskStore
from subagents.message_bus import MessageBus, TeamConfig


IDLE_TIMEOUT = 60
POLL_INTERVAL = 5
WORK_LIMIT = 50


class AutonomousAgent:
    def __init__(
        self,
        name: str,
        role: str,
        prompt: str,
        provider: BaseLLMProvider,
        model: str,
        bus: MessageBus,
        task_store: TaskStore,
        tools: ToolRegistry,
        system: str = "",
    ):
        self.name = name
        self.role = role
        self.prompt = prompt
        self.provider = provider
        self.model = model
        self.bus = bus
        self.task_store = task_store
        self.tools = tools
        self.system = system
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> str:
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return f"Autonomous agent '{self.name}' started"

    def stop(self) -> str:
        self._running = False
        return f"Autonomous agent '{self.name}' stopping"

    def _run_loop(self) -> None:
        while self._running:
            try:
                self._work_phase()
                if not self._running:
                    break
                resume = self._idle_poll()
                if not resume:
                    self._running = False
                    break
            except Exception:
                time.sleep(POLL_INTERVAL)

    def _work_phase(self) -> None:
        messages = [{"role": "user", "content": self.prompt}]

        for _ in range(WORK_LIMIT):
            if not self._running:
                break

            inbox = self.bus.read_inbox_parsed(self.name)
            if inbox:
                inbox_text = "\n".join(
                    f"[{m.get('from', '?')}]: {m.get('content', '')}" for m in inbox
                )
                messages.append(
                    {
                        "role": "user",
                        "content": f"<inbox>\n{inbox_text}\n</inbox>",
                    }
                )

            response = self.provider.chat(
                messages=messages,
                model=self.model,
                tools=self.tools.get_schemas() if self.tools.list_tools() else None,
                system=self.system,
                max_tokens=8000,
            )

            assistant_msg = {"role": "assistant", "content": response.content or ""}
            if response.tool_calls:
                assistant_msg["tool_calls"] = [
                    {"id": tc.id, "name": tc.name, "input": tc.input}
                    for tc in response.tool_calls
                ]
            messages.append(assistant_msg)

            if response.stop_reason != "tool_use":
                break

            for tc in response.tool_calls:
                if tc.name == "idle":
                    return
                output = self.tools.dispatch(tc.name, **tc.input)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": str(output)[:50000],
                    }
                )

            self._inject_identity(messages)

    def _idle_poll(self) -> bool:
        for _ in range(IDLE_TIMEOUT // POLL_INTERVAL):
            if not self._running:
                return False
            time.sleep(POLL_INTERVAL)

            inbox = self.bus.read_inbox_parsed(self.name)
            if inbox:
                return True

            claimed = self._scan_and_claim()
            if claimed:
                return True

        return False

    def _scan_and_claim(self) -> dict | None:
        unclaimed = self.task_store.find_unclaimed()
        if unclaimed:
            task = unclaimed[0]
            task["owner"] = self.name
            task["status"] = "in_progress"
            self.task_store.save(task)
            return task
        return None

    def _inject_identity(self, messages: list[dict]) -> None:
        if len(messages) <= 3:
            identity = (
                f"<identity>You are '{self.name}', role: {self.role}. "
                f"Continue your work.</identity>"
            )
            messages.insert(0, {"role": "user", "content": identity})
            messages.insert(
                1, {"role": "assistant", "content": f"I am {self.name}. Continuing."}
            )
