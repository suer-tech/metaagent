"""MetaAgent Phase 3: Code generation with subagents and background tasks."""

from __future__ import annotations
import json
from pathlib import Path

from core.llm_provider import BaseLLMProvider
from core.tool_registry import ToolRegistry
from sandbox.file_tools import run_write, run_bash
from task_system.task_manager import TaskManager, TaskStore
from subagents.subagent import SubAgent
from subagents.background import BackgroundManager


class CodeGenerator:
    SYSTEM_PROMPT = """You are an expert Python developer. Generate clean, working code.
Requirements:
- Use type hints
- Include docstrings
- Handle errors properly
- Follow PEP 8
- Use only standard library + specified dependencies

Return the complete file content. No explanations, just code."""

    def __init__(
        self,
        provider: BaseLLMProvider,
        model: str,
        task_manager: TaskManager,
        bg_manager: BackgroundManager,
    ):
        self.provider = provider
        self.model = model
        self.task_manager = task_manager
        self.bg_manager = bg_manager

    def generate(self, architecture: dict, sandbox_path: Path) -> dict:
        results = {"files": {}, "errors": []}
        agent_name = architecture.get("name", "agent")

        file_structure = architecture.get("file_structure", {})
        tools_spec = architecture.get("tools", [])
        system_prompt = architecture.get("system_prompt", "")
        dependencies = architecture.get("dependencies", [])

        self.task_manager.create(f"Generate agent: {agent_name}")
        tasks = []

        for filename, desc in file_structure.items():
            task = self.task_manager.create(f"Generate {filename}: {desc}")
            tasks.append((filename, desc, task["id"]))

        for filename, desc, task_id in tasks:
            try:
                code = self._generate_file(filename, desc, architecture, sandbox_path)
                filepath = sandbox_path / filename
                filepath.parent.mkdir(parents=True, exist_ok=True)
                filepath.write_text(code, encoding="utf-8")
                results["files"][filename] = len(code)
                self.task_manager.update(task_id, status="completed")
            except Exception as e:
                results["errors"].append(f"{filename}: {e}")
                self.task_manager.update(task_id, status="completed")

        if tools_spec:
            try:
                tools_code = self._generate_tools_file(tools_spec, sandbox_path)
                filepath = sandbox_path / "tools.py"
                filepath.write_text(tools_code, encoding="utf-8")
                results["files"]["tools.py"] = len(tools_code)
            except Exception as e:
                results["errors"].append(f"tools.py: {e}")

        config = self._generate_config(architecture)
        config_path = sandbox_path / "config.yaml"
        config_path.write_text(config, encoding="utf-8")
        results["files"]["config.yaml"] = len(config)

        init_path = sandbox_path / "__init__.py"
        if not init_path.exists():
            init_path.write_text("", encoding="utf-8")

        return results

    def _generate_file(
        self, filename: str, description: str, architecture: dict, sandbox_path: Path
    ) -> str:
        agent_name = architecture.get("name", "agent")
        system_prompt = architecture.get("system_prompt", "")
        tools_spec = architecture.get("tools", [])
        mode = architecture.get("mode", "subagent")

        tool_names = [t["name"] for t in tools_spec]
        tool_schemas = json.dumps(tools_spec, indent=2)

        prompt = (
            f"Generate a Python file: {filename}\n"
            f"Description: {description}\n"
            f"Agent name: {agent_name}\n"
            f"System prompt: {system_prompt}\n"
            f"Mode: {mode}\n"
            f"Tool names: {tool_names}\n"
            f"Tool schemas: {tool_schemas}\n\n"
            f"Generate complete, working Python code. No markdown, no explanations."
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            system=self.SYSTEM_PROMPT,
            max_tokens=8000,
        )

        code = response.content
        if code.startswith("```python"):
            code = code.split("\n", 1)[1].rsplit("```", 1)[0]
        elif code.startswith("```"):
            code = code.split("\n", 1)[1].rsplit("```", 1)[0]

        return code.strip()

    def _generate_tools_file(self, tools_spec: list[dict], sandbox_path: Path) -> str:
        tools_json = json.dumps(tools_spec, indent=2)
        prompt = (
            f"Generate a tools.py file with the following tool specifications:\n"
            f"{tools_json}\n\n"
            f"Each tool should be a Python function that:\n"
            f"1. Takes the specified parameters\n"
            f"2. Returns a string result\n"
            f"3. Handles errors gracefully\n"
            f"4. Has a docstring matching the description\n\n"
            f"Also include a TOOL_SCHEMAS list and a TOOL_HANDLERS dict for registration.\n"
            f"Generate complete, working Python code only."
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            system=self.SYSTEM_PROMPT,
            max_tokens=8000,
        )

        code = response.content
        if code.startswith("```python"):
            code = code.split("\n", 1)[1].rsplit("```", 1)[0]
        elif code.startswith("```"):
            code = code.split("\n", 1)[1].rsplit("```", 1)[0]

        return code.strip()

    def _generate_config(self, architecture: dict) -> str:
        import yaml

        config = {
            "agent": {
                "name": architecture.get("name", "agent"),
                "description": architecture.get("description", ""),
                "system_prompt": architecture.get("system_prompt", ""),
                "mode": architecture.get("mode", "subagent"),
            },
            "llm": {
                "provider": "anthropic",
                "model": "claude-sonnet-4-20250514",
            },
            "tools": [t["name"] for t in architecture.get("tools", [])],
            "dependencies": architecture.get("dependencies", []),
        }
        return yaml.dump(config, default_flow_style=False, allow_unicode=True)

    def _generate_readme(self, architecture: dict, sandbox_path: Path) -> None:
        plan = f"""# {architecture.get("name", "Agent")}

{architecture.get("description", "")}

## Setup
```bash
pip install -r requirements.txt
```

## Run
```bash
python main.py
```

## Tools
"""
        for tool in architecture.get("tools", []):
            plan += f"- **{tool['name']}**: {tool.get('description', '')}\n"

        (sandbox_path / "README.md").write_text(plan, encoding="utf-8")
