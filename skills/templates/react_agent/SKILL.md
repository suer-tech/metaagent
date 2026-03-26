---
name: react_agent
description: ReAct agent pattern — agent loop with tool use, planning, and execution
---
# ReAct Agent Pattern

## Architecture
The agent operates in a Think → Act → Observe loop:
1. **Think**: LLM analyzes the current state and decides what to do
2. **Act**: LLM calls a tool (bash, read_file, write_file, etc.)
3. **Observe**: Tool result is fed back to LLM
4. Repeat until LLM returns text without tool calls

## Required Components
- `agent_loop.py`: Core ReAct loop (StateGraph with call_model → execute_tools nodes)
- `tool_registry.py`: Dispatch map for tool handlers
- `file_tools.py`: read/write/edit/bash with sandbox restriction
- `context_manager.py`: Context compression for long sessions

## System Prompt Template
```
You are {agent_name}, {agent_description}.
Your goal: {goal_description}

Available tools:
{tool_descriptions}

Think step by step. Use tools when needed. Return final answer when done.
```

## Implementation Pattern
```python
# LangGraph StateGraph
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    iteration: int

graph = StateGraph(AgentState)
graph.add_node("call_model", call_model)
graph.add_node("execute_tools", execute_tools)
graph.add_edge(START, "call_model")
graph.add_conditional_edges("call_model", should_continue, {"continue": "execute_tools", "end": END})
graph.add_edge("execute_tools", "call_model")
```
