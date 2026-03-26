"""Log analyzer — analyzes agent execution logs for MetaAgent.

Reads steps.jsonl from agent runs and detects:
- Crashes (too few steps, no completion)
- Loops (same tool repeated)
- Tool errors (blocked, error in result)
- Security events (injection, secrets)
- Performance issues (too many steps)

Does NOT check task results — only execution health.
"""

import json
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class LogIssue:
    severity: str  # critical, high, medium, low, info
    category: str  # crash, loop, error, security, performance
    description: str
    step: int | None = None
    fix_hint: str = ""


@dataclass
class TaskLogAnalysis:
    task_id: str
    steps_count: int
    has_completion: bool
    total_time_seconds: float
    issues: list[LogIssue] = field(default_factory=list)
    tool_usage: dict[str, int] = field(default_factory=dict)
    events_summary: dict[str, int] = field(default_factory=dict)

    @property
    def healthy(self) -> bool:
        return not any(i.severity in ("critical", "high") for i in self.issues)


class LogAnalyzer:
    """Analyzes agent execution logs."""

    def analyze_run(self, run_dir: Path) -> list[TaskLogAnalysis]:
        """Analyze all tasks in a run directory."""
        summary_file = run_dir / "summary.json"
        if not summary_file.exists():
            # No summary — check for individual task dirs
            analyses = []
            for task_dir in sorted(run_dir.iterdir()):
                if task_dir.is_dir() and not task_dir.name.startswith("."):
                    analysis = self.analyze_task_log(task_dir)
                    if analysis.steps_count > 0:
                        analyses.append(analysis)
            return analyses

        summary = json.loads(summary_file.read_text())
        analyses = []

        for task in summary.get("tasks", []):
            task_dir = run_dir / task["task_id"]
            analysis = self.analyze_task_log(task_dir)
            analyses.append(analysis)

        return analyses

    def analyze_task_log(self, task_dir: Path) -> TaskLogAnalysis:
        """Analyze a single task's logs."""
        task_id = task_dir.name
        steps_file = task_dir / "steps.jsonl"

        if not steps_file.exists():
            return TaskLogAnalysis(
                task_id=task_id,
                steps_count=0,
                has_completion=False,
                total_time_seconds=0,
                issues=[
                    LogIssue(
                        severity="critical",
                        category="crash",
                        description="No logs produced — agent crashed before first step",
                        fix_hint="Check imports, API key, and harness connection",
                    )
                ],
            )

        steps = []
        for line in steps_file.read_text().strip().split("\n"):
            if line.strip():
                try:
                    steps.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

        if not steps:
            return TaskLogAnalysis(
                task_id=task_id,
                steps_count=0,
                has_completion=False,
                total_time_seconds=0,
                issues=[
                    LogIssue(
                        severity="critical",
                        category="crash",
                        description="Empty log file",
                    )
                ],
            )

        # Basic stats
        tool_usage = {}
        events_summary = {}
        has_completion = False
        start_time = None
        end_time = None

        for step in steps:
            event = step.get("event", "unknown")
            events_summary[event] = events_summary.get(event, 0) + 1

            if event == "task_start":
                start_time = step.get("timestamp", 0)
            elif event == "task_end":
                end_time = step.get("timestamp", 0)
            elif event == "tool_call":
                tool = step.get("tool", "unknown")
                tool_usage[tool] = tool_usage.get(tool, 0) + 1
            elif event == "completion":
                has_completion = True

        total_time = (end_time - start_time) if start_time and end_time else 0

        # Detect issues
        issues = self._detect_issues(
            steps, tool_usage, events_summary, has_completion, total_time
        )

        return TaskLogAnalysis(
            task_id=task_id,
            steps_count=len(steps),
            has_completion=has_completion,
            total_time_seconds=total_time,
            issues=issues,
            tool_usage=tool_usage,
            events_summary=events_summary,
        )

    def _detect_issues(
        self,
        steps: list[dict],
        tool_usage: dict[str, int],
        events_summary: dict[str, int],
        has_completion: bool,
        total_time: float,
    ) -> list[LogIssue]:
        issues = []

        # 1. Too few steps (likely crash)
        if len(steps) <= 2:
            issues.append(
                LogIssue(
                    severity="critical",
                    category="crash",
                    description=f"Only {len(steps)} steps — agent crashed or exited immediately",
                    fix_hint="Check agent startup code, imports, API key",
                )
            )

        # 2. No completion
        if not has_completion and len(steps) > 5:
            issues.append(
                LogIssue(
                    severity="high",
                    category="crash",
                    description="Agent ran but never reached completion",
                    fix_hint="Agent may be stuck, hitting errors, or running out of steps",
                )
            )

        # 3. Near max steps (potential stagnation)
        tool_call_count = events_summary.get("tool_call", 0)
        if tool_call_count >= 25:
            issues.append(
                LogIssue(
                    severity="medium",
                    category="performance",
                    description=f"Agent used {tool_call_count}/30 steps — near limit",
                    fix_hint="Agent may be stuck in a loop or task is too complex",
                )
            )

        # 4. Tool loops (same tool called too many times)
        for tool, count in tool_usage.items():
            if count >= 5:
                issues.append(
                    LogIssue(
                        severity="high",
                        category="loop",
                        description=f"Tool '{tool}' called {count} times — possible loop",
                        fix_hint="Improve system prompt to encourage diverse tool usage",
                    )
                )

        # 5. Tool errors
        tool_errors = 0
        for step in steps:
            if step.get("event") == "tool_call":
                result = step.get("result_preview", "")
                if '"error"' in result or '"blocked"' in result.lower():
                    tool_errors += 1
        if tool_errors > 2:
            issues.append(
                LogIssue(
                    severity="high",
                    category="error",
                    description=f"{tool_errors} tool calls returned errors",
                    fix_hint="Check tool schemas and VM compatibility",
                )
            )

        # 6. Security events
        security_events = events_summary.get("security", 0)
        if security_events > 3:
            issues.append(
                LogIssue(
                    severity="medium",
                    category="security",
                    description=f"{security_events} security events — check for false positives",
                    fix_hint="Review security patterns — may be too aggressive",
                )
            )

        # 7. Failed hops
        failed_hops = sum(
            1 for s in steps if s.get("event") == "hop" and s.get("status") == "failed"
        )
        if failed_hops >= 3:
            issues.append(
                LogIssue(
                    severity="high",
                    category="error",
                    description=f"{failed_hops} failed hops in reasoning chain",
                    fix_hint="Agent may be using wrong tools or misinterpreting results",
                )
            )

        # 8. No tool calls at all
        if events_summary.get("tool_call", 0) == 0 and len(steps) > 3:
            issues.append(
                LogIssue(
                    severity="high",
                    category="crash",
                    description="Agent ran but made no tool calls",
                    fix_hint="LLM may not be returning structured output correctly",
                )
            )

        # 9. LLM errors
        for step in steps:
            if step.get("event") == "llm_response":
                if "error" in step.get("reasoning", "").lower():
                    issues.append(
                        LogIssue(
                            severity="critical",
                            category="crash",
                            description=f"LLM error in reasoning: {step['reasoning'][:100]}",
                            fix_hint="Check API key, model name, and network connection",
                        )
                    )
                    break

        return issues

    def generate_report(self, analyses: list[TaskLogAnalysis]) -> str:
        """Generate human-readable report."""
        lines = ["=== Log Analysis Report ===\n"]

        healthy = sum(1 for a in analyses if a.healthy)
        lines.append(f"Tasks analyzed: {len(analyses)}")
        lines.append(f"Healthy: {healthy}/{len(analyses)}\n")

        for analysis in analyses:
            status = "OK" if analysis.healthy else "ISSUES"
            lines.append(
                f"[{status}] {analysis.task_id}: {analysis.steps_count} steps, "
                f"completion={analysis.has_completion}, time={analysis.total_time_seconds:.1f}s"
            )

            if analysis.issues:
                for issue in analysis.issues:
                    icon = {
                        "critical": "!!",
                        "high": "!",
                        "medium": "~",
                        "low": ".",
                        "info": "i",
                    }.get(issue.severity, "?")
                    lines.append(f"  [{icon}] {issue.category}: {issue.description}")
                    if issue.fix_hint:
                        lines.append(f"      Fix: {issue.fix_hint}")

            if analysis.tool_usage:
                tools = ", ".join(
                    f"{t}={c}"
                    for t, c in sorted(analysis.tool_usage.items(), key=lambda x: -x[1])
                )
                lines.append(f"  Tools: {tools}")

        return "\n".join(lines)
