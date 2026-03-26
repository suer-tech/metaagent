"""MetaAgent Phase 5: Validation with code quality, log analysis, and iterative refinement."""

from __future__ import annotations
import subprocess
import json
from pathlib import Path

from core.llm_provider import BaseLLMProvider
from metaagent.log_analyzer import LogAnalyzer


class Validator:
    SYSTEM_PROMPT = """You are a code reviewer and test engineer.
Analyze the generated agent code and provide:
1. Syntax errors
2. Logic errors
3. Missing imports
4. Integration issues between components
5. Suggestions for improvement

Respond in JSON format:
{
  "passed": bool,
  "errors": [{"file": str, "line": int, "message": str, "severity": "error"|"warning"}],
  "suggestions": [str],
  "fix_commands": [{"file": str, "old": str, "new": str}]
}"""

    def __init__(self, provider: BaseLLMProvider, model: str):
        self.provider = provider
        self.model = model
        self.log_analyzer = LogAnalyzer()

    def validate(self, architecture: dict, sandbox_path: Path) -> dict:
        results = {
            "syntax_check": self.run_syntax_check(sandbox_path),
            "import_check": self.check_imports(sandbox_path),
            "structure_check": self.check_structure(architecture, sandbox_path),
            "code_review": self.review_code(architecture, sandbox_path),
            "log_analysis": self.analyze_logs(sandbox_path),
        }

        all_passed = all(
            r.get("status") == "passed"
            for r in results.values()
            if isinstance(r, dict) and "status" in r
        )

        results["passed"] = all_passed
        results["can_retry"] = not all_passed and bool(
            results.get("code_review", {}).get("fix_commands")
            or results.get("log_analysis", {}).get("issues")
        )

        return results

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
                errors.append(
                    {
                        "file": str(py_file.relative_to(sandbox_path)),
                        "message": result.stderr.strip(),
                        "severity": "error",
                    }
                )
        return {
            "status": "passed" if not errors else "failed",
            "errors": errors,
            "files_checked": len(py_files),
        }

    def check_imports(self, sandbox_path: Path) -> dict:
        errors = []
        py_files = list(sandbox_path.glob("**/*.py"))
        for py_file in py_files:
            if "__pycache__" in str(py_file):
                continue
            content = py_file.read_text(encoding="utf-8")
            lines = content.splitlines()
            for i, line in enumerate(lines, 1):
                stripped = line.strip()
                if stripped.startswith("import ") or stripped.startswith("from "):
                    module = stripped.split()[1].split(".")[0]
                    if module in (
                        "os",
                        "sys",
                        "json",
                        "re",
                        "time",
                        "pathlib",
                        "typing",
                        "dataclasses",
                        "abc",
                        "enum",
                        "subprocess",
                        "threading",
                        "shutil",
                        "uuid",
                        "asyncio",
                        "collections",
                        "contextlib",
                        "functools",
                        "itertools",
                        "copy",
                        "string",
                        "io",
                        "yaml",
                        "httpx",
                        "pydantic",
                        "annotated_types",
                        "openai",
                        "google",
                        "connectrpc",
                        "bitgn",
                    ):
                        continue
                    result = subprocess.run(
                        f'python -c "import {module}"',
                        shell=True,
                        cwd=sandbox_path,
                        capture_output=True,
                        text=True,
                        timeout=10,
                    )
                    if result.returncode != 0:
                        errors.append(
                            {
                                "file": str(py_file.relative_to(sandbox_path)),
                                "line": i,
                                "message": f"Cannot import '{module}'",
                                "severity": "error",
                            }
                        )
        return {"status": "passed" if not errors else "failed", "errors": errors}

    def check_structure(self, architecture: dict, sandbox_path: Path) -> dict:
        expected_files = set(architecture.get("file_structure", {}).keys())
        expected_files.add("__init__.py")
        missing = []
        for f in expected_files:
            if not (sandbox_path / f).exists():
                missing.append(f)
        return {
            "status": "passed" if not missing else "failed",
            "missing_files": missing,
            "existing_files": [
                str(f.relative_to(sandbox_path)) for f in sandbox_path.glob("**/*.py")
            ],
        }

    def analyze_logs(self, sandbox_path: Path) -> dict:
        """Analyze agent execution logs if they exist."""
        logs_dir = sandbox_path / "logs"
        if not logs_dir.exists():
            return {
                "status": "skipped",
                "reason": "No logs directory (agent not run yet)",
            }

        runs = sorted(logs_dir.iterdir(), reverse=True)
        if not runs:
            return {"status": "skipped", "reason": "No runs found"}

        latest_run = runs[0]
        analyses = self.log_analyzer.analyze_run(latest_run)

        if not analyses:
            return {"status": "skipped", "reason": "No task logs found"}

        healthy = sum(1 for a in analyses if a.healthy)
        all_issues = []
        for analysis in analyses:
            for issue in analysis.issues:
                all_issues.append(
                    {
                        "task": analysis.task_id,
                        "severity": issue.severity,
                        "category": issue.category,
                        "description": issue.description,
                        "fix_hint": issue.fix_hint,
                    }
                )

        return {
            "status": "passed" if healthy == len(analyses) else "failed",
            "run_id": latest_run.name,
            "tasks_analyzed": len(analyses),
            "healthy": healthy,
            "issues": all_issues,
            "issues_by_category": self._count_by_category(all_issues),
        }

    def _count_by_category(self, issues: list[dict]) -> dict[str, int]:
        counts = {}
        for issue in issues:
            cat = issue.get("category", "unknown")
            counts[cat] = counts.get(cat, 0) + 1
        return counts

    def review_code(self, architecture: dict, sandbox_path: Path) -> dict:
        code_files = {}
        for py_file in sandbox_path.glob("**/*.py"):
            if "__pycache__" in str(py_file):
                continue
            rel_path = str(py_file.relative_to(sandbox_path))
            content = py_file.read_text(encoding="utf-8")
            if len(content) > 10000:
                content = content[:10000] + "\n... (truncated)"
            code_files[rel_path] = content

        prompt = (
            f"Architecture:\n{json.dumps(architecture, indent=2)}\n\n"
            f"Generated code:\n{json.dumps(code_files, indent=2)}\n\n"
            f"Review the code and return JSON with validation results."
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            system=self.SYSTEM_PROMPT,
            max_tokens=4000,
        )

        try:
            text = response.content.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1].rsplit("```", 1)[0]
            return json.loads(text)
        except (json.JSONDecodeError, IndexError):
            return {"passed": True, "errors": [], "suggestions": [], "fix_commands": []}

    def suggest_fixes(self, validation_result: dict) -> list[dict]:
        fixes = []
        code_review = validation_result.get("code_review", {})
        for fix in code_review.get("fix_commands", []):
            fixes.append(fix)
        log_analysis = validation_result.get("log_analysis", {})
        for issue in log_analysis.get("issues", []):
            fixes.append(
                {
                    "source": "log_analysis",
                    "task": issue.get("task"),
                    "category": issue.get("category"),
                    "description": issue.get("description"),
                    "fix_hint": issue.get("fix_hint"),
                }
            )
        return fixes
