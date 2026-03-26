"""MetaAgent Core — LangGraph StateGraph orchestrating 5 phases."""

from __future__ import annotations
import json
from pathlib import Path
from typing import Annotated, Any
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

from core.llm_provider import BaseLLMProvider, LLMProviderFactory
from core.tool_registry import ToolRegistry
from core.context_manager import ContextManager
from sandbox.sandbox_manager import SandboxManager
from sandbox.file_tools import run_read, run_write, run_bash
from task_system.task_manager import TaskManager, TaskStore
from skills.skill_loader import SkillLoader
from subagents.background import BackgroundManager
from metaagent.requirement_analyzer import RequirementAnalyzer
from metaagent.architect import Architect
from metaagent.code_generator import CodeGenerator
from metaagent.sandbox_runner import SandboxRunner
from metaagent.validator import Validator


class MetaAgentState(TypedDict):
    user_request: str
    requirements: dict
    architecture: dict
    generated_code: dict
    sandbox_result: dict
    validation_result: dict
    current_phase: str
    user_approval: bool | None
    iteration: int
    max_iterations: int
    plan_text: str
    messages: Annotated[list[dict], add_messages]
    needs_human_input: bool
    human_input_prompt: str
    human_response: str


class MetaAgent:
    MAX_GENERATION_ITERATIONS = 3

    def __init__(
        self,
        provider: BaseLLMProvider,
        model: str,
        sandbox_base_dir: str | Path = "./agents_registry",
        skills_dir: str | Path = "./skills/templates",
    ):
        self.provider = provider
        self.model = model
        self.sandbox_manager = SandboxManager(sandbox_base_dir)
        self.skill_loader = SkillLoader(Path(skills_dir))
        self.context_manager = ContextManager()
        self.bg_manager = BackgroundManager()

        tasks_dir = Path(sandbox_base_dir) / ".tasks"
        task_store = TaskStore(tasks_dir)
        self.task_manager = TaskManager(task_store)

        self.analyzer = RequirementAnalyzer(provider, model, self.skill_loader)
        self.architect = Architect(provider, model, self.skill_loader)
        self.code_generator = CodeGenerator(
            provider, model, self.task_manager, self.bg_manager
        )
        self.sandbox_runner = SandboxRunner(self.sandbox_manager, self.bg_manager)
        self.validator = Validator(provider, model)

        self._graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(MetaAgentState)

        graph.add_node("requirements", self._requirements_node)
        graph.add_node("human_approval", self._human_approval_node)
        graph.add_node("architecture", self._architecture_node)
        graph.add_node("codegen", self._codegen_node)
        graph.add_node("sandbox", self._sandbox_node)
        graph.add_node("validation", self._validation_node)

        graph.add_edge(START, "requirements")
        graph.add_conditional_edges(
            "requirements",
            self._route_after_requirements,
            {"ask_user": "human_approval", "continue": "architecture"},
        )
        graph.add_conditional_edges(
            "human_approval",
            self._route_after_approval,
            {"architecture": "architecture", "codegen": "codegen", "end": END},
        )
        graph.add_conditional_edges(
            "architecture",
            self._route_after_architecture,
            {"ask_user": "human_approval", "codegen": "codegen"},
        )
        graph.add_edge("codegen", "sandbox")
        graph.add_edge("sandbox", "validation")
        graph.add_conditional_edges(
            "validation",
            self._route_after_validation,
            {"passed": END, "retry": "codegen", "failed": END},
        )

        return graph.compile()

    def _requirements_node(self, state: MetaAgentState) -> dict:
        requirements = self.analyzer.analyze(state["user_request"])
        questions = self.analyzer.generate_questions(requirements)

        if questions and state.get("user_approval") is None:
            prompt = "I have some questions to clarify your requirements:\n"
            for i, q in enumerate(questions, 1):
                prompt += f"{i}. {q}\n"
            return {
                "requirements": requirements,
                "current_phase": "requirements",
                "needs_human_input": True,
                "human_input_prompt": prompt,
                "messages": [{"role": "assistant", "content": prompt}],
            }

        return {
            "requirements": requirements,
            "current_phase": "requirements",
            "needs_human_input": False,
        }

    def _architecture_node(self, state: MetaAgentState) -> dict:
        requirements = state.get("requirements", {})
        architecture = self.architect.design(requirements)
        plan = self.architect.generate_plan(architecture)

        return {
            "architecture": architecture,
            "plan_text": plan,
            "current_phase": "architecture",
            "needs_human_input": True,
            "human_input_prompt": f"Here's my plan:\n\n{plan}\n\nApprove? (yes/no/modify)",
            "messages": [
                {"role": "assistant", "content": f"Architecture plan:\n\n{plan}"}
            ],
        }

    def _human_approval_node(self, state: MetaAgentState) -> dict:
        response = state.get("human_response", "").strip().lower()
        phase = state.get("current_phase", "")

        if phase == "architecture":
            if response in ("no", "n", "modify", "change"):
                return {
                    "needs_human_input": True,
                    "human_input_prompt": "What changes would you like?",
                }
            return {"user_approval": True, "needs_human_input": False}

        if phase == "requirements":
            answers_text = state.get("human_response", "")
            if answers_text and state.get("requirements"):
                try:
                    answers = json.loads(answers_text)
                except json.JSONDecodeError:
                    answers = {"response": answers_text}
                refined = self.analyzer.refine(state["requirements"], answers)
                return {
                    "requirements": refined,
                    "user_approval": True,
                    "needs_human_input": False,
                }
            return {"user_approval": True, "needs_human_input": False}

        return {"user_approval": True, "needs_human_input": False}

    def _codegen_node(self, state: MetaAgentState) -> dict:
        architecture = state.get("architecture", {})
        agent_name = architecture.get("name", "unnamed_agent")

        sandbox_path = self.sandbox_manager.create(agent_name)
        results = self.code_generator.generate(architecture, sandbox_path)

        return {
            "generated_code": results,
            "current_phase": "codegen",
            "iteration": state.get("iteration", 0) + 1,
        }

    def _sandbox_node(self, state: MetaAgentState) -> dict:
        architecture = state.get("architecture", {})
        agent_name = architecture.get("name", "unnamed_agent")

        try:
            sandbox_path = self.sandbox_manager.get_path(agent_name)
        except FileNotFoundError:
            return {
                "sandbox_result": {"status": "error", "reason": "Sandbox not found"}
            }

        setup_result = self.sandbox_runner.setup(architecture, sandbox_path)
        syntax_result = self.sandbox_runner.run_syntax_check(sandbox_path)

        # Run full agent check (syntax, imports, smoke tests, unit tests)
        full_check = self.sandbox_runner.run_full_check(sandbox_path)

        return {
            "sandbox_result": {
                "setup": setup_result,
                "syntax": syntax_result,
                "full_check": full_check,
                "path": str(sandbox_path),
            },
            "current_phase": "sandbox",
        }

    def _validation_node(self, state: MetaAgentState) -> dict:
        architecture = state.get("architecture", {})
        agent_name = architecture.get("name", "unnamed_agent")

        try:
            sandbox_path = self.sandbox_manager.get_path(agent_name)
        except FileNotFoundError:
            return {
                "validation_result": {"passed": False, "error": "Sandbox not found"}
            }

        validation = self.validator.validate(architecture, sandbox_path)
        return {"validation_result": validation, "current_phase": "validation"}

    def _route_after_requirements(self, state: MetaAgentState) -> str:
        if state.get("needs_human_input"):
            return "ask_user"
        return "continue"

    def _route_after_approval(self, state: MetaAgentState) -> str:
        phase = state.get("current_phase", "")
        if phase == "requirements":
            return "architecture"
        if phase == "architecture":
            return "codegen"
        return "end"

    def _route_after_architecture(self, state: MetaAgentState) -> str:
        if state.get("needs_human_input") and state.get("user_approval") is None:
            return "ask_user"
        return "codegen"

    def _route_after_validation(self, state: MetaAgentState) -> str:
        validation = state.get("validation_result", {})
        sandbox = state.get("sandbox_result", {})

        # Check if full agent check passed
        full_check = sandbox.get("full_check", {})
        if full_check and not full_check.get("ready", True):
            issues = full_check.get("issues", [])
            if issues:
                iteration = state.get("iteration", 0)
                max_iter = state.get("max_iterations", self.MAX_GENERATION_ITERATIONS)
                if iteration < max_iter:
                    return "retry"

        if validation.get("passed"):
            return "passed"
        iteration = state.get("iteration", 0)
        max_iter = state.get("max_iterations", self.MAX_GENERATION_ITERATIONS)
        if iteration < max_iter:
            return "retry"
        return "failed"

    def run(self, user_request: str) -> dict:
        initial_state: MetaAgentState = {
            "user_request": user_request,
            "requirements": {},
            "architecture": {},
            "generated_code": {},
            "sandbox_result": {},
            "validation_result": {},
            "current_phase": "start",
            "user_approval": None,
            "iteration": 0,
            "max_iterations": self.MAX_GENERATION_ITERATIONS,
            "plan_text": "",
            "messages": [],
            "needs_human_input": False,
            "human_input_prompt": "",
            "human_response": "",
        }
        result = self._graph.invoke(initial_state)
        return result

    def run_interactive(self, user_request: str) -> str:
        config = {"configurable": {"thread_id": "meta_session"}}
        initial_state: MetaAgentState = {
            "user_request": user_request,
            "requirements": {},
            "architecture": {},
            "generated_code": {},
            "sandbox_result": {},
            "validation_result": {},
            "current_phase": "start",
            "user_approval": None,
            "iteration": 0,
            "max_iterations": self.MAX_GENERATION_ITERATIONS,
            "plan_text": "",
            "messages": [],
            "needs_human_input": False,
            "human_input_prompt": "",
            "human_response": "",
        }

        result = self._graph.invoke(initial_state, config)
        return json.dumps(result, indent=2, default=str)

    def continue_with_response(self, response: str, config: dict | None = None) -> dict:
        if config is None:
            config = {"configurable": {"thread_id": "meta_session"}}
        self._graph.update_state(
            config,
            {"human_response": response, "needs_human_input": False},
        )
        return self._graph.invoke(None, config)

    def get_status(self) -> str:
        tasks = self.task_manager.list_json()
        completed = sum(1 for t in tasks if t.get("status") == "completed")
        total = len(tasks)
        return f"Tasks: {completed}/{total} completed"
