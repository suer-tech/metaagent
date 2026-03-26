"""s04 — Disposable subagent with fresh context."""

from __future__ import annotations
from core.llm_provider import BaseLLMProvider
from core.tool_registry import ToolRegistry


class SubAgent:
    MAX_ITERATIONS = 30
    MAX_OUTPUT = 50000

    def __init__(
        self,
        provider: BaseLLMProvider,
        model: str,
        system: str,
        tools: ToolRegistry,
        max_iterations: int = 30,
    ):
        self.provider = provider
        self.model = model
        self.system = system
        self.tools = tools
        self.max_iterations = max_iterations

    def run(self, prompt: str) -> str:
        messages = [{"role": "user", "content": prompt}]

        for _ in range(self.max_iterations):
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
                output = self.tools.dispatch(tc.name, **tc.input)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": str(output)[: self.MAX_OUTPUT],
                    }
                )

        last = messages[-1]
        return last.get("content", "") or "(no summary)"
