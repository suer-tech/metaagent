"""MetaAgent Phase 2: Architecture design and planning."""

from __future__ import annotations
import json
from core.llm_provider import BaseLLMProvider
from skills.skill_loader import SkillLoader


class Architect:
    SYSTEM_PROMPT = """You are an AI agent architect. Given requirements, design a complete agent architecture.

Your output must be a JSON object with:
- name: agent name (snake_case)
- description: one-line description
- agent_type: "simple" | "complex" | "scale"
- file_structure: dict of {filename: description} for files to create
- tools: list of {name, description, input_schema, handler_code_hint}
- skills: list of {name, description}
- system_prompt: the agent's system prompt
- subagents: list of {name, role, purpose} (empty if simple)
- message_bus: bool
- protocols: list of protocol names
- mode: "subagent" | "team" | "autonomous"
- dependencies: list of pip packages needed
- test_plan: list of test scenarios

Design principles:
- Keep it minimal but functional
- Use existing patterns (ReAct, TodoWrite, etc.)
- Generate code that actually works
- Include proper error handling"""

    def __init__(
        self, provider: BaseLLMProvider, model: str, skill_loader: SkillLoader
    ):
        self.provider = provider
        self.model = model
        self.skill_loader = skill_loader

    def design(self, requirements: dict) -> dict:
        agent_type = requirements.get("agent_type", "simple")

        relevant_skills = []
        pattern = requirements.get("architecture_pattern", "react")
        if pattern == "react":
            relevant_skills.append(self.skill_loader.get_content("react_agent"))
        elif pattern == "multi_agent":
            relevant_skills.append(self.skill_loader.get_content("multi_agent"))
        if requirements.get("background_needed"):
            relevant_skills.append(self.skill_loader.get_content("background_task"))

        skills_text = "\n\n".join(relevant_skills)

        prompt = (
            f"Requirements:\n{json.dumps(requirements, indent=2)}\n\n"
            f"Relevant architecture patterns:\n{skills_text}\n\n"
            f"Design the agent architecture. Return JSON only."
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            system=self.SYSTEM_PROMPT,
            max_tokens=8000,
        )

        return self._parse_response(response.content)

    def generate_plan(self, architecture: dict) -> str:
        lines = [
            f"# Agent: {architecture.get('name', 'unnamed')}",
            f"**Description:** {architecture.get('description', 'N/A')}",
            f"**Type:** {architecture.get('agent_type', 'simple')}",
            f"**Mode:** {architecture.get('mode', 'subagent')}",
            "",
            "## Files to create:",
        ]
        for fname, desc in architecture.get("file_structure", {}).items():
            lines.append(f"- `{fname}`: {desc}")

        lines.append("\n## Tools:")
        for tool in architecture.get("tools", []):
            lines.append(f"- **{tool['name']}**: {tool.get('description', '')}")

        if architecture.get("subagents"):
            lines.append("\n## Subagents:")
            for sa in architecture["subagents"]:
                lines.append(
                    f"- **{sa['name']}** ({sa.get('role', '')}): {sa.get('purpose', '')}"
                )

        lines.append("\n## Test plan:")
        for test in architecture.get("test_plan", []):
            lines.append(f"- {test}")

        return "\n".join(lines)

    def _parse_response(self, content: str) -> dict:
        try:
            text = content.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1].rsplit("```", 1)[0]
            return json.loads(text)
        except (json.JSONDecodeError, IndexError):
            return {
                "name": "unnamed_agent",
                "description": "Auto-generated agent",
                "agent_type": "simple",
                "file_structure": {
                    "agent.py": "Main agent file",
                    "config.yaml": "Configuration",
                },
                "tools": [],
                "skills": [],
                "system_prompt": "You are a helpful AI agent.",
                "subagents": [],
                "message_bus": False,
                "protocols": [],
                "mode": "subagent",
                "dependencies": [],
                "test_plan": [],
            }
