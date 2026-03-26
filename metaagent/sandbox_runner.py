"""MetaAgent Phase 4: Sandbox execution, testing, and agent verification."""

from __future__ import annotations
import subprocess
from pathlib import Path

from sandbox.sandbox_manager import SandboxManager
from subagents.background import BackgroundManager
from metaagent.test_runner import TestRunner


class SandboxRunner:
    def __init__(self, sandbox_manager: SandboxManager, bg_manager: BackgroundManager):
        self.sandbox = sandbox_manager
        self.bg = bg_manager
        self.test_runner = TestRunner()

    def setup(self, architecture: dict, sandbox_path: Path) -> dict:
        result = {"deps_installed": False, "errors": []}

        deps = architecture.get("dependencies", [])
        if deps:
            install_result = self.install_deps(sandbox_path, deps)
            if "Error" in install_result:
                result["errors"].append(install_result)
            else:
                result["deps_installed"] = True

        requirements_path = sandbox_path / "requirements.txt"
        if not requirements_path.exists() and deps:
            requirements_path.write_text("\n".join(deps) + "\n", encoding="utf-8")

        return result

    def install_deps(self, sandbox_path: Path, deps: list[str] | None = None) -> str:
        if deps:
            pip_cmd = f"pip install {' '.join(deps)}"
        else:
            req_file = sandbox_path / "requirements.txt"
            if req_file.exists():
                pip_cmd = f"pip install -r {req_file}"
            else:
                return "No dependencies to install"

        result = subprocess.run(
            pip_cmd,
            shell=True,
            cwd=sandbox_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            return f"Error installing deps: {result.stderr.strip()[:500]}"
        return f"Installed: {result.stdout.strip()[:500]}"

    def run_agent(self, sandbox_path: Path, test_input: str = "Hello") -> dict:
        main_file = sandbox_path / "main.py"
        agent_file = sandbox_path / "agent.py"

        if main_file.exists():
            cmd = f'python main.py --input "{test_input}"'
        elif agent_file.exists():
            cmd = f"python -c \"from agent import *; print('Agent loaded')\""
        else:
            return {"status": "skipped", "reason": "No main.py or agent.py found"}

        result = subprocess.run(
            cmd,
            shell=True,
            cwd=sandbox_path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        return {
            "status": "passed" if result.returncode == 0 else "failed",
            "stdout": result.stdout[:5000],
            "stderr": result.stderr[:5000],
            "returncode": result.returncode,
        }

    def run_syntax_check(self, sandbox_path: Path) -> dict:
        errors = []
        py_files = list(sandbox_path.glob("**/*.py"))
        for py_file in py_files:
            if "__pycache__" in str(py_file):
                continue
            result = subprocess.run(
                f"python -m py_compile {py_file}",
                shell=True,
                cwd=sandbox_path,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                errors.append(f"{py_file.name}: {result.stderr.strip()}")
        return {
            "status": "passed" if not errors else "failed",
            "errors": errors,
            "files_checked": len(py_files),
        }

    def run_full_check(self, sandbox_path: Path) -> dict:
        """Run comprehensive agent check via TestRunner.

        Returns:
            {
                "syntax": {...},
                "imports": {...},
                "smoke": {...},
                "unit_tests": {...},
                "logs": {...},
                "ready": bool,
                "issues": [str]
            }
        """
        result = self.test_runner.full_check(sandbox_path)
        ready, issues = self.test_runner.is_agent_ready(result)
        result["ready"] = ready
        result["issues"] = issues
        return result

    def cleanup(self, sandbox_path: Path) -> None:
        pycache = sandbox_path / "__pycache__"
        if pycache.exists():
            import shutil

            shutil.rmtree(pycache)
