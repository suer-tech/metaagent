"""s02 — Tool registry with dispatch map pattern."""

from __future__ import annotations
from typing import Callable, Any
from pydantic import BaseModel, Field


class ToolSchema(BaseModel):
    name: str
    description: str = ""
    input_schema: dict = Field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )


class ToolRegistry:
    def __init__(self):
        self._handlers: dict[str, Callable] = {}
        self._schemas: dict[str, ToolSchema] = {}

    def register(
        self,
        name: str,
        handler: Callable,
        description: str = "",
        input_schema: dict | None = None,
    ) -> None:
        self._handlers[name] = handler
        schema = input_schema or {"type": "object", "properties": {}}
        self._schemas[name] = ToolSchema(
            name=name, description=description, input_schema=schema
        )

    def get_handler(self, name: str) -> Callable | None:
        return self._handlers.get(name)

    def get_schemas(self) -> list[dict]:
        result = []
        for schema in self._schemas.values():
            result.append(schema.model_dump())
        return result

    def get_schemas_anthropic(self) -> list[dict]:
        return self.get_schemas()

    def get_schemas_openai(self) -> list[dict]:
        result = []
        for schema in self._schemas.values():
            result.append(
                {
                    "type": "function",
                    "function": {
                        "name": schema.name,
                        "description": schema.description,
                        "parameters": schema.input_schema,
                    },
                }
            )
        return result

    def dispatch(self, name: str, **kwargs) -> str:
        handler = self._handlers.get(name)
        if handler is None:
            return f"Error: Unknown tool '{name}'"
        try:
            result = handler(**kwargs)
            return str(result)[:50000]
        except Exception as e:
            return f"Error executing tool '{name}': {e}"

    def list_tools(self) -> list[str]:
        return list(self._handlers.keys())

    def has_tool(self, name: str) -> bool:
        return name in self._handlers

    def remove(self, name: str) -> None:
        self._handlers.pop(name, None)
        self._schemas.pop(name, None)
