---
name: multi_agent
description: Multi-agent system with teams, protocols, and autonomous agents
---
# Multi-Agent System Pattern

## Architecture
System of persistent agents that collaborate through message passing:
- **Lead**: Orchestrator that assigns tasks and coordinates
- **Teammates**: Persistent agents with their own LLM, context, and tools
- **MessageBus**: JSONL-based async communication (inbox files)
- **Protocols**: Structured request-response patterns (shutdown, plan approval)

## Required Components
- `teammate.py`: Long-lived agent with its own agent loop
- `message_bus.py`: JSONL inbox files for async communication
- `protocols.py`: Shutdown and plan approval FSM
- `autonomous.py`: Self-organizing agents that claim tasks from the board

## Communication Pattern
```
.json/team/config.json     — team roster (name, role, status)
.json/team/inbox/lead.jsonl   — messages to lead
.json/team/inbox/coder.jsonl  — messages to coder
```

## Agent Lifecycle
```
spawn → WORKING → IDLE → (poll inbox + task board) → WORKING → ... → SHUTDOWN
```

## Protocol States
```
[pending] --approve--> [approved]
[pending] --reject---> [rejected]
```
