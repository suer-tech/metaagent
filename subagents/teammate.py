"""s09 — Long-lived teammate agents."""

from __future__ import annotations
import threading
import time
from pathlib import Path

from core.llm_provider import BaseLLMProvider
from core.tool_registry import ToolRegistry
from subagents.message_bus import MessageBus, TeamConfig


class TeammateManager:
    MAX_WORK_ITERATIONS = 50

    def __init__(
        self,
        team_dir: Path,
        bus: MessageBus,
        provider_factory: callable,
        tools: ToolRegistry,
        system: str = "",
    ):
        self.dir = Path(team_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.config = TeamConfig(self.dir / "config.json")
        self.bus = bus
        self.provider_factory = provider_factory
        self.tools = tools
        self.system = system
        self._threads: dict[str, threading.Thread] = {}
        self._running: dict[str, bool] = {}

    def spawn(
        self,
        name: str,
        role: str,
        prompt: str,
        provider_name: str = "anthropic",
        model: str = "",
    ) -> str:
        if self.config.get_member(name):
            return f"Teammate '{name}' already exists"
        self.config.add_member(name, role)
        self._running[name] = True
        thread = threading.Thread(
            target=self._teammate_loop,
            args=(name, role, prompt, provider_name, model),
            daemon=True,
        )
        self._threads[name] = thread
        thread.start()
        return f"Spawned teammate '{name}' (role: {role})"

    def shutdown(self, name: str) -> str:
        self._running[name] = False
        self.config.update_status(name, "shutdown")
        return f"Shutdown signal sent to '{name}'"

    def get_status(self, name: str) -> str:
        member = self.config.get_member(name)
        if member:
            return member.get("status", "unknown")
        return "not found"

    def _teammate_loop(
        self, name: str, role: str, prompt: str, provider_name: str, model: str
    ) -> None:
        try:
            provider = self.provider_factory(provider_name)
            if not model:
                model = "claude-sonnet-4-20250514"

            messages = [{"role": "user", "content": prompt}]

            while self._running.get(name, False):
                self.config.update_status(name, "working")

                inbox = self.bus.read_inbox_parsed(name)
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

                for _ in range(self.MAX_WORK_ITERATIONS):
                    if not self._running.get(name, False):
                        break

                    response = provider.chat(
                        messages=messages,
                        model=model,
                        tools=self.tools.get_schemas()
                        if self.tools.list_tools()
                        else None,
                        system=self.system,
                        max_tokens=8000,
                    )

                    assistant_msg = {
                        "role": "assistant",
                        "content": response.content or "",
                    }
                    if response.tool_calls:
                        assistant_msg["tool_calls"] = [
                            {"id": tc.id, "name": tc.name, "input": tc.input}
                            for tc in response.tool_calls
                        ]
                    messages.append(assistant_msg)

                    if response.stop_reason != "tool_use":
                        break

                    for tc in response.tool_calls:
                        output = self.tools.dispatch(tc.name, **tc.input)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": str(output)[:50000],
                            }
                        )

                self.config.update_status(name, "idle")
                time.sleep(5)

        except Exception as e:
            self.config.update_status(name, "error")
        finally:
            self.config.update_status(name, "shutdown")
