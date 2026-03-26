"""s01 — Agent loop built on LangGraph StateGraph."""

from __future__ import annotations
from typing import Annotated, Any
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from core.llm_provider import BaseLLMProvider, LLMResponse
from core.tool_registry import ToolRegistry


class AgentState(TypedDict):
    messages: Annotated[list[dict], add_messages]
    iteration: int


class AgentLoop:
    MAX_TOKENS = 8000

    def __init__(
        self,
        provider: BaseLLMProvider,
        model: str,
        system: str,
        tools: ToolRegistry,
        max_iterations: int = 50,
    ):
        self.provider = provider
        self.model = model
        self.system = system
        self.tools = tools
        self.max_iterations = max_iterations
        self._graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(AgentState)

        graph.add_node("call_model", self._call_model)
        graph.add_node("execute_tools", self._execute_tools)

        graph.add_edge(START, "call_model")
        graph.add_conditional_edges(
            "call_model",
            self._should_continue,
            {"continue": "execute_tools", "end": END},
        )
        graph.add_edge("execute_tools", "call_model")

        return graph.compile()

    def _call_model(self, state: AgentState) -> dict:
        messages = state["messages"]
        iteration = state.get("iteration", 0)

        if iteration >= self.max_iterations:
            return {
                "messages": [
                    {"role": "assistant", "content": "Max iterations reached."}
                ]
            }

        response = self.provider.chat(
            messages=messages,
            model=self.model,
            tools=self.tools.get_schemas() if self.tools.list_tools() else None,
            system=self.system,
            max_tokens=self.MAX_TOKENS,
        )

        assistant_msg = {"role": "assistant", "content": response.content or ""}
        if response.tool_calls:
            assistant_msg["tool_calls"] = [
                {"id": tc.id, "name": tc.name, "input": tc.input}
                for tc in response.tool_calls
            ]

        return {"messages": [assistant_msg], "iteration": iteration + 1}

    def _execute_tools(self, state: AgentState) -> dict:
        last_msg = state["messages"][-1]
        tool_calls = last_msg.get("tool_calls", [])

        results = []
        for tc in tool_calls:
            output = self.tools.dispatch(tc["name"], **tc["input"])
            results.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": str(output)[:50000],
                }
            )

        return {"messages": results}

    def _should_continue(self, state: AgentState) -> str:
        last_msg = state["messages"][-1]
        if last_msg.get("tool_calls"):
            return "continue"
        return "end"

    def run(self, user_message: str) -> str:
        initial_state: AgentState = {
            "messages": [{"role": "user", "content": user_message}],
            "iteration": 0,
        }
        result = self._graph.invoke(initial_state)
        last_msg = result["messages"][-1]
        return last_msg.get("content", "")

    def run_with_history(self, messages: list[dict]) -> tuple[str, list[dict]]:
        state: AgentState = {
            "messages": messages,
            "iteration": 0,
        }
        result = self._graph.invoke(state)
        last_msg = result["messages"][-1]
        return last_msg.get("content", ""), result["messages"]
