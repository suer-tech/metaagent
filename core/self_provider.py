"""SelfLLMProvider — uses the current session's LLM via callback instead of API."""

from __future__ import annotations
from collections.abc import Generator
from typing import Callable, Optional

from core.llm_provider import BaseLLMProvider, LLMResponse, ToolCall


class SelfLLMProvider(BaseLLMProvider):
    """LLM provider that delegates to a callback function.

    Instead of making API calls, this provider calls a user-supplied
    function that returns LLM responses. This allows using the current
    LLM session (e.g., opencode) as the backend for the metaagent.

    The callback receives:
        messages: list[dict]   - conversation history
        model: str             - model name
        tools: list[dict]|None - tool schemas
        system: str            - system prompt

    And must return an LLMResponse.
    """

    def __init__(
        self, callback: Callable[[list[dict], str, list[dict] | None, str], LLMResponse]
    ):
        self._callback = callback

    def chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> LLMResponse:
        return self._callback(messages, model, tools, system)

    def stream_chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> Generator[str, None, None]:
        response = self.chat(messages, model, tools, system, max_tokens)
        yield response.content
