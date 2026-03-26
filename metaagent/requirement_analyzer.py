"""MetaAgent Phase 1: Requirement analysis with interactive Q&A."""

from __future__ import annotations
import json
from core.llm_provider import BaseLLMProvider
from skills.skill_loader import SkillLoader


class RequirementAnalyzer:
    SYSTEM_PROMPT = """You are a requirements analyst for AI agent development.
Your job is to understand what kind of AI agent the user needs and produce structured requirements.

Analyze the user's request and determine:
1. agent_type: "simple" (1-5 components, single-pass) | "complex" (5+ components, iterative) | "scale" (10+ components, multi-agent)
2. components: which building blocks are needed from [tools, skills, subagents, background_tasks, message_bus, protocols, autonomous, worktree]
3. llm_provider: "anthropic" | "openai" | "local"
4. llm_model: specific model name
5. tools_needed: list of tools with name, description, and whether they need API access
6. architecture_pattern: "react" | "multi_agent" | "autonomous_team"
7. sandbox_needed: bool
8. background_needed: bool
9. worktree_needed: bool
10. questions: list of clarifying questions for the user (max 5)

Respond in JSON format only."""

    def __init__(
        self, provider: BaseLLMProvider, model: str, skill_loader: SkillLoader
    ):
        self.provider = provider
        self.model = model
        self.skill_loader = skill_loader

    def analyze(self, user_request: str) -> dict:
        skill_descriptions = self.skill_loader.get_descriptions()
        prompt = (
            f"Available skill templates:\n{skill_descriptions}\n\n"
            f"User request:\n{user_request}\n\n"
            f"Produce structured requirements as JSON."
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            system=self.SYSTEM_PROMPT,
            max_tokens=4000,
        )

        return self._parse_response(response.content)

    def generate_questions(self, requirements: dict) -> list[str]:
        questions = requirements.get("questions", [])
        if questions:
            return questions[:5]

        prompt = (
            f"Based on these requirements:\n{json.dumps(requirements, indent=2)}\n\n"
            "Generate 3-5 clarifying questions to better understand the user's needs. "
            "Return as JSON array of strings."
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            system=self.SYSTEM_PROMPT,
            max_tokens=2000,
        )

        try:
            text = response.content.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1].rsplit("```", 1)[0]
            return json.loads(text)
        except (json.JSONDecodeError, IndexError):
            return [
                "What is the primary use case?",
                "What APIs or services should the agent interact with?",
            ]

    def refine(self, requirements: dict, answers: dict[str, str]) -> dict:
        prompt = (
            f"Original requirements:\n{json.dumps(requirements, indent=2)}\n\n"
            f"User answers to clarifying questions:\n{json.dumps(answers, indent=2)}\n\n"
            "Refine the requirements based on the answers. Return updated JSON."
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            system=self.SYSTEM_PROMPT,
            max_tokens=4000,
        )

        return self._parse_response(response.content)

    def _parse_response(self, content: str) -> dict:
        try:
            text = content.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1].rsplit("```", 1)[0]
            return json.loads(text)
        except (json.JSONDecodeError, IndexError):
            return {
                "agent_type": "simple",
                "components": ["tools"],
                "llm_provider": "anthropic",
                "llm_model": "claude-sonnet-4-20250514",
                "tools_needed": [],
                "architecture_pattern": "react",
                "sandbox_needed": True,
                "background_needed": False,
                "worktree_needed": False,
                "questions": [],
            }
