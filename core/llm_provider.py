"""s09 — Multi-provider LLM abstraction layer."""

import os
import json
from abc import ABC, abstractmethod
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    usage: dict = field(default_factory=dict)
    stop_reason: str = "end_turn"  # "end_turn" | "tool_use"


class BaseLLMProvider(ABC):
    @abstractmethod
    def chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> LLMResponse:
        pass

    @abstractmethod
    def stream_chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> Generator[str, None, None]:
        pass


class AnthropicProvider(BaseLLMProvider):
    def __init__(self, api_key: Optional[str] = None):
        from anthropic import Anthropic

        self.client = Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))

    def chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> LLMResponse:
        kwargs = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools

        response = self.client.messages.create(**kwargs)

        content = ""
        tool_calls = []
        for block in response.content:
            if block.type == "text":
                content += block.text
            elif block.type == "tool_use":
                tool_calls.append(
                    ToolCall(id=block.id, name=block.name, input=block.input)
                )

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=response.model,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
            stop_reason=response.stop_reason,
        )

    def stream_chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ):
        kwargs = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools

        with self.client.messages.stream(**kwargs) as stream:
            for text in stream.text_stream:
                yield text


class OpenAIProvider(BaseLLMProvider):
    def __init__(self, api_key: Optional[str] = None):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key or os.environ.get("OPENAI_API_KEY"))

    def chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> LLMResponse:
        formatted_messages = []
        if system:
            formatted_messages.append({"role": "system", "content": system})
        formatted_messages.extend(messages)

        kwargs = {
            "model": model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
        }

        openai_tools = None
        if tools:
            openai_tools = []
            for t in tools:
                openai_tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": t["name"],
                            "description": t.get("description", ""),
                            "parameters": t.get("input_schema", {}),
                        },
                    }
                )
            kwargs["tools"] = openai_tools

        response = self.client.chat.completions.create(**kwargs)
        choice = response.choices[0]

        content = choice.message.content or ""
        tool_calls = []
        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        input=json.loads(tc.function.arguments),
                    )
                )

        stop_reason = "tool_use" if tool_calls else "end_turn"

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=response.model,
            usage={
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
            },
            stop_reason=stop_reason,
        )

    def stream_chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ):
        formatted_messages = []
        if system:
            formatted_messages.append({"role": "system", "content": system})
        formatted_messages.extend(messages)

        kwargs = {
            "model": model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
            "stream": True,
        }

        if tools:
            openai_tools = []
            for t in tools:
                openai_tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": t["name"],
                            "description": t.get("description", ""),
                            "parameters": t.get("input_schema", {}),
                        },
                    }
                )
            kwargs["tools"] = openai_tools

        stream = self.client.chat.completions.create(**kwargs)
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content


class LocalProvider(BaseLLMProvider):
    def __init__(self, base_url: str = "http://localhost:11434"):
        import httpx

        self.base_url = base_url
        self.client = httpx.Client(timeout=120.0)

    def chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> LLMResponse:
        import httpx

        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
        }
        if system:
            payload["messages"] = [{"role": "system", "content": system}] + messages

        try:
            resp = self.client.post(
                f"{self.base_url}/v1/chat/completions", json=payload
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"].get("content", "")
            return LLMResponse(
                content=content,
                model=model,
                stop_reason="end_turn",
            )
        except httpx.HTTPError:
            payload_ollama = {
                "model": model,
                "messages": payload["messages"],
                "stream": False,
            }
            resp = self.client.post(f"{self.base_url}/api/chat", json=payload_ollama)
            resp.raise_for_status()
            data = resp.json()
            content = data.get("message", {}).get("content", "")
            return LLMResponse(
                content=content,
                model=model,
                stop_reason="end_turn",
            )

    def stream_chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ):
        response = self.chat(messages, model, tools, system, max_tokens)
        yield response.content


class OpenRouterProvider(BaseLLMProvider):
    BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(self, api_key: Optional[str] = None):
        from openai import OpenAI

        self.client = OpenAI(
            base_url=self.BASE_URL,
            api_key=api_key or os.environ.get("OPENROUTER_API_KEY"),
        )

    def chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> LLMResponse:
        formatted_messages = []
        if system:
            formatted_messages.append({"role": "system", "content": system})
        formatted_messages.extend(messages)

        kwargs = {
            "model": model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
        }

        if tools:
            openai_tools = []
            for t in tools:
                openai_tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": t["name"],
                            "description": t.get("description", ""),
                            "parameters": t.get("input_schema", {}),
                        },
                    }
                )
            kwargs["tools"] = openai_tools

        response = self.client.chat.completions.create(**kwargs)
        choice = response.choices[0]

        content = choice.message.content or ""
        tool_calls = []
        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        input=json.loads(tc.function.arguments),
                    )
                )

        stop_reason = "tool_use" if tool_calls else "end_turn"

        usage = {}
        if response.usage:
            usage = {
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
            }

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=response.model or model,
            usage=usage,
            stop_reason=stop_reason,
        )

    def stream_chat(
        self,
        messages: list[dict],
        model: str,
        tools: Optional[list[dict]] = None,
        system: str = "",
        max_tokens: int = 8000,
    ) -> Generator[str, None, None]:
        formatted_messages = []
        if system:
            formatted_messages.append({"role": "system", "content": system})
        formatted_messages.extend(messages)

        kwargs = {
            "model": model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
            "stream": True,
        }

        if tools:
            openai_tools = []
            for t in tools:
                openai_tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": t["name"],
                            "description": t.get("description", ""),
                            "parameters": t.get("input_schema", {}),
                        },
                    }
                )
            kwargs["tools"] = openai_tools

        stream = self.client.chat.completions.create(**kwargs)
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content


class LLMProviderFactory:
    _providers = {
        "anthropic": AnthropicProvider,
        "openai": OpenAIProvider,
        "openrouter": OpenRouterProvider,
        "local": LocalProvider,
    }

    @classmethod
    def create(cls, provider_name: str, **kwargs) -> BaseLLMProvider:
        if provider_name not in cls._providers:
            raise ValueError(
                f"Unknown provider: {provider_name}. "
                f"Available: {list(cls._providers.keys())}"
            )
        return cls._providers[provider_name](**kwargs)

    @classmethod
    def register(cls, name: str, provider_class: type):
        cls._providers[name] = provider_class
