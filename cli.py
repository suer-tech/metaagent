"""CLI interface for MetaAgent — Typer + Rich + prompt_toolkit."""

from __future__ import annotations
import json
import os
import sys
from pathlib import Path

import typer
import yaml
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.table import Table
from rich.prompt import Prompt

app = typer.Typer(name="metaagent", help="MetaAgent — AI agent factory")
console = Console()


def load_config(config_path: str = "config.yaml") -> dict:
    path = Path(config_path)
    if path.exists():
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def create_provider(config: dict, provider_name: str = ""):
    from core.llm_provider import LLMProviderFactory

    meta = config.get("metaagent", {})
    provider_name = provider_name or meta.get("provider", "anthropic")

    provider_config = config.get("providers", {}).get(provider_name, {})
    api_key_env = provider_config.get("api_key_env", "")
    api_key = os.environ.get(api_key_env, "") if api_key_env else ""

    if provider_name == "local":
        base_url = provider_config.get("base_url", "http://localhost:11434")
        return LLMProviderFactory.create(provider_name, base_url=base_url)

    return LLMProviderFactory.create(provider_name, api_key=api_key)


@app.command()
def create(
    request: str = typer.Argument(None, help="Description of the agent you need"),
    provider: str = typer.Option("", help="LLM provider (anthropic/openai/local)"),
    model: str = typer.Option("", help="Model name"),
    config_file: str = typer.Option("config.yaml", help="Config file path"),
):
    """Create a new AI agent."""
    config = load_config(config_file)
    meta = config.get("metaagent", {})
    model = model or meta.get("model", "claude-sonnet-4-20250514")

    llm_provider = create_provider(config, provider)

    from metaagent.meta_core import MetaAgent
    from skills.skill_loader import SkillLoader

    skills_dir = Path(__file__).parent / "skills" / "templates"
    agent = MetaAgent(
        provider=llm_provider,
        model=model,
        sandbox_base_dir=config.get("sandbox", {}).get("base_dir", "./agents_registry"),
        skills_dir=skills_dir,
    )

    if not request:
        console.print(
            Panel(
                "[bold cyan]MetaAgent — AI Agent Factory[/bold cyan]\n"
                "Describe what kind of agent you need.",
                title="Welcome",
            )
        )
        request = Prompt.ask("What agent do you need?")

    console.print(f"\n[bold green]Creating agent:[/bold green] {request}\n")

    with console.status("[bold green]Analyzing requirements..."):
        result = agent.run(request)

    phase = result.get("current_phase", "unknown")

    if result.get("needs_human_input"):
        prompt_text = result.get("human_input_prompt", "")
        console.print(Panel(prompt_text, title="MetaAgent", border_style="cyan"))
        response = Prompt.ask("Your response")
        result = agent.continue_with_response(response)

    if result.get("plan_text"):
        console.print(
            Panel(
                Markdown(result["plan_text"]),
                title="Architecture Plan",
                border_style="green",
            )
        )

    if result.get("validation_result", {}).get("passed"):
        agent_name = result.get("architecture", {}).get("name", "agent")
        console.print(
            Panel(
                f"[bold green]Agent '{agent_name}' created successfully![/bold green]\n"
                f"Location: ./agents_registry/{agent_name}/",
                title="Done",
                border_style="green",
            )
        )
    else:
        console.print(
            Panel(
                f"[yellow]Generation completed with status: {phase}[/yellow]\n"
                f"Check ./agents_registry/ for generated files.",
                title="Result",
                border_style="yellow",
            )
        )


@app.command()
def chat(
    provider: str = typer.Option("", help="LLM provider"),
    model: str = typer.Option("", help="Model name"),
    config_file: str = typer.Option("config.yaml", help="Config file path"),
):
    """Interactive chat with MetaAgent."""
    config = load_config(config_file)
    meta = config.get("metaagent", {})
    model = model or meta.get("model", "claude-sonnet-4-20250514")

    llm_provider = create_provider(config, provider)

    from metaagent.meta_core import MetaAgent

    skills_dir = Path(__file__).parent / "skills" / "templates"
    agent = MetaAgent(
        provider=llm_provider,
        model=model,
        sandbox_base_dir=config.get("sandbox", {}).get("base_dir", "./agents_registry"),
        skills_dir=skills_dir,
    )

    console.print(
        Panel(
            "[bold cyan]MetaAgent Interactive Mode[/bold cyan]\n"
            "Type 'quit' or 'exit' to stop.\n"
            "Type 'status' to see task status.",
            title="Chat",
        )
    )

    while True:
        user_input = Prompt.ask("\n[bold green]You[/bold green]")
        if user_input.lower() in ("quit", "exit"):
            break
        if user_input.lower() == "status":
            console.print(agent.get_status())
            continue

        with console.status("[bold green]Working..."):
            result = agent.run(user_input)

        if result.get("needs_human_input"):
            prompt_text = result.get("human_input_prompt", "")
            console.print(Panel(prompt_text, title="MetaAgent", border_style="cyan"))
            response = Prompt.ask("Your response")
            result = agent.continue_with_response(response)

        if result.get("plan_text"):
            console.print(
                Panel(Markdown(result["plan_text"]), title="Plan", border_style="green")
            )

        validation = result.get("validation_result", {})
        if validation:
            status = "passed" if validation.get("passed") else "failed"
            console.print(
                f"Validation: [bold]{'[green]PASSED' if validation.get('passed') else '[red]FAILED'}[/bold]"
            )


@app.command()
def list_agents(
    config_file: str = typer.Option("config.yaml", help="Config file path"),
):
    """List all created agents."""
    config = load_config(config_file)
    base_dir = config.get("sandbox", {}).get("base_dir", "./agents_registry")
    sandbox_dir = Path(base_dir)

    if not sandbox_dir.exists():
        console.print("[yellow]No agents created yet.[/yellow]")
        return

    table = Table(title="Created Agents")
    table.add_column("Name", style="cyan")
    table.add_column("Files", style="green")
    table.add_column("Config", style="yellow")

    for agent_dir in sorted(sandbox_dir.iterdir()):
        if agent_dir.is_dir() and not agent_dir.name.startswith("."):
            py_files = list(agent_dir.glob("**/*.py"))
            config_file_path = agent_dir / "config.yaml"
            has_config = "Yes" if config_file_path.exists() else "No"
            table.add_row(agent_dir.name, str(len(py_files)), has_config)

    console.print(table)


@app.command()
def run(
    agent_name: str = typer.Argument(..., help="Name of the agent to run"),
    input_text: str = typer.Option("Hello", help="Input text for the agent"),
    config_file: str = typer.Option("config.yaml", help="Config file path"),
):
    """Run a created agent."""
    config = load_config(config_file)
    base_dir = config.get("sandbox", {}).get("base_dir", "./agents_registry")
    agent_path = Path(base_dir) / agent_name

    if not agent_path.exists():
        console.print(f"[red]Agent '{agent_name}' not found.[/red]")
        return

    main_file = agent_path / "main.py"
    if main_file.exists():
        import subprocess

        result = subprocess.run(
            f'python {main_file} --input "{input_text}"',
            shell=True,
            cwd=agent_path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.stdout:
            console.print(Panel(result.stdout, title=f"Output: {agent_name}"))
        if result.stderr:
            console.print(Panel(result.stderr, title="Errors", border_style="red"))
    else:
        console.print(f"[yellow]No main.py found in {agent_name}[/yellow]")


@app.command()
def skills(
    config_file: str = typer.Option("config.yaml", help="Config file path"),
):
    """List available skill templates."""
    skills_dir = Path(__file__).parent / "skills" / "templates"
    from skills.skill_loader import SkillLoader

    loader = SkillLoader(skills_dir)
    names = loader.list_skills()

    table = Table(title="Available Skills")
    table.add_column("Name", style="cyan")
    table.add_column("Description", style="green")

    for name in names:
        desc = loader.skills[name]["meta"].get("description", "")
        table.add_row(name, desc)

    console.print(table)


@app.command()
def test(
    agent_name: str = typer.Argument(..., help="Name of the agent to test"),
    live: bool = typer.Option(
        False, "--live", help="Run live test on BitGN (requires API key)"
    ),
    task_id: str = typer.Option("t01", help="Task ID for live test"),
    config_file: str = typer.Option("config.yaml", help="Config file path"),
):
    """Test an existing agent — syntax, imports, smoke, unit tests, logs."""
    config = load_config(config_file)
    base_dir = config.get("sandbox", {}).get("base_dir", "./agents_registry")
    agent_dir = Path(base_dir) / agent_name

    if not agent_dir.exists():
        console.print(f"[red]Agent '{agent_name}' not found.[/red]")
        return

    from metaagent.test_runner import TestRunner
    from metaagent.log_analyzer import LogAnalyzer

    runner = TestRunner()

    console.print(
        Panel(
            f"[bold]Testing agent: {agent_name}[/bold]\n{agent_dir.absolute()}",
            title="MetaAgent Test",
        )
    )

    # Run checks
    console.print("\n[bold]1. Syntax check[/bold]")
    r = runner.run_syntax_check(agent_dir)
    style = "green" if r["status"] == "passed" else "red"
    console.print(f"  [{style}]{r['status']}[/{style}] — {r['files_checked']} files")

    console.print("[bold]2. Import check[/bold]")
    r = runner.run_import_check(agent_dir)
    style = "green" if r["status"] == "passed" else "red"
    console.print(f"  [{style}]{r['status']}[/{style}]")
    if r.get("errors"):
        for e in r["errors"]:
            console.print(f"    [red]{e}[/red]")

    console.print("[bold]3. Startup check[/bold]")
    r = runner.run_startup_check(agent_dir)
    style = "green" if r["status"] == "passed" else "red"
    console.print(f"  [{style}]{r['status']}[/{style}] — {r.get('output', '')[:100]}")

    console.print("[bold]4. Smoke test[/bold]")
    r = runner.run_smoke_test(agent_dir)
    style = "green" if r["status"] == "passed" else "red"
    console.print(f"  [{style}]{r['status']}[/{style}]")
    if r.get("output"):
        for line in r["output"].split("\n"):
            if line.strip():
                console.print(f"    {line}")

    console.print("[bold]5. Unit tests[/bold]")
    r = runner.run_unit_tests(agent_dir)
    style = "green" if r["status"] == "passed" else "red"
    console.print(
        f"  [{style}]{r['status']}[/{style}] — {r['passed']} passed, {r['failed']} failed"
    )

    console.print("[bold]6. API key[/bold]")
    r = runner.check_api_key(agent_dir)
    style = "green" if r["status"] == "passed" else "red"
    console.print(
        f"  [{style}]{r['status']}[/{style}] — {r.get('source', r.get('reason', ''))}"
    )

    console.print("[bold]7. Logs[/bold]")
    r = runner.check_logs_exist(agent_dir)
    console.print(f"  {r}")

    if live:
        console.print("\n[bold]8. Live test[/bold]")
        api = runner.check_api_key(agent_dir)
        if api["status"] != "passed":
            console.print("  [yellow]Skipped — no API key[/yellow]")
        else:
            r = runner.run_live_test(agent_dir, task_id)
            style = "green" if r["status"] == "passed" else "red"
            console.print(f"  [{style}]{r['status']}[/{style}] — {r.get('output', '')}")

    # Analyze logs
    logs_dir = agent_dir / "logs"
    if logs_dir.exists():
        runs = sorted(logs_dir.iterdir(), reverse=True)
        if runs:
            console.print(f"\n[bold]Log analysis (latest: {runs[0].name})[/bold]")
            analyzer = LogAnalyzer()
            analyses = analyzer.analyze_run(runs[0])
            report = analyzer.generate_report(analyses)
            console.print(Panel(report, title="Log Analysis", border_style="blue"))

    # Final verdict
    full = runner.full_check(agent_dir)
    ready, issues = runner.is_agent_ready(full)
    if ready:
        console.print(
            Panel("[bold green]Agent is READY[/bold green]", border_style="green")
        )
    else:
        console.print(
            Panel(
                f"[bold red]Agent has {len(issues)} issues:[/bold red]\n"
                + "\n".join(f"  - {i}" for i in issues),
                border_style="red",
            )
        )


if __name__ == "__main__":
    app()
