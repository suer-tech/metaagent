"""Tests for MetaAgent system — all modules."""

import json
import os
import sys
import tempfile
import shutil
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


# ==================== Test ToolRegistry ====================


def test_tool_registry():
    from core.tool_registry import ToolRegistry

    registry = ToolRegistry()
    registry.register(
        "echo",
        lambda text: f"echo: {text}",
        description="Echo text",
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    )

    assert registry.has_tool("echo")
    assert not registry.has_tool("missing")
    assert registry.dispatch("echo", text="hello") == "echo: hello"
    assert "Error" in registry.dispatch("unknown")
    assert len(registry.get_schemas()) == 1
    assert registry.list_tools() == ["echo"]

    registry.remove("echo")
    assert not registry.has_tool("echo")
    print("  [PASS] ToolRegistry")


# ==================== Test Sandbox ====================


def test_sandbox_manager():
    from sandbox.sandbox_manager import SandboxManager

    with tempfile.TemporaryDirectory() as tmpdir:
        sm = SandboxManager(tmpdir)

        path = sm.create("test_agent")
        assert path.exists()
        assert sm.exists("test_agent")
        assert "test_agent" in sm.list_sandboxes()

        sm.destroy("test_agent")
        assert not sm.exists("test_agent")
    print("  [PASS] SandboxManager")


def test_file_tools():
    from sandbox.file_tools import safe_path, run_write, run_read, run_edit, run_bash

    with tempfile.TemporaryDirectory() as tmpdir:
        sandbox = Path(tmpdir)

        # write
        result = run_write("test.txt", "hello world", sandbox)
        assert "Written" in result

        # read
        content = run_read("test.txt", sandbox)
        assert content == "hello world"

        # edit
        result = run_edit("test.txt", "hello", "goodbye", sandbox)
        assert "Edited" in result
        content = run_read("test.txt", sandbox)
        assert content == "goodbye world"

        # bash
        result = run_bash("echo test", sandbox)
        assert "test" in result

        # safe_path escape
        try:
            safe_path("../etc/passwd", sandbox)
            assert False, "Should have raised ValueError"
        except ValueError:
            pass
    print("  [PASS] FileTools")


# ==================== Test TaskSystem ====================


def test_todo_manager():
    from task_system.task_manager import TodoManager

    todo = TodoManager()
    result = todo.update(
        [
            {"id": 1, "text": "Task 1", "status": "pending"},
            {"id": 2, "text": "Task 2", "status": "in_progress"},
        ]
    )
    assert "[ ]" in result
    assert "[>]" in result

    # Can't have 2 in_progress
    try:
        todo.update(
            [
                {"id": 1, "text": "Task 1", "status": "in_progress"},
                {"id": 2, "text": "Task 2", "status": "in_progress"},
            ]
        )
        assert False, "Should have raised ValueError"
    except ValueError:
        pass

    # Nag reminder: check_nag increments counter, so set to 1 to get None at 2
    todo._rounds_since_update = 1
    assert todo.check_nag() is None  # becomes 2
    todo._rounds_since_update = 2
    assert todo.check_nag() is not None  # becomes 3, triggers nag
    print("  [PASS] TodoManager")


def test_task_manager():
    from task_system.task_manager import TaskStore, TaskManager

    with tempfile.TemporaryDirectory() as tmpdir:
        store = TaskStore(Path(tmpdir))
        tm = TaskManager(store)

        # Create
        t1 = tm.create("Task 1", "Description 1")
        assert t1["id"] == 1
        assert t1["status"] == "pending"

        t2 = tm.create("Task 2", blocked_by=[t1["id"]])
        assert t2["blockedBy"] == [1]

        # Update
        tm.update(t1["id"], status="completed")
        t2_updated = tm.get(t2["id"])
        assert 1 not in t2_updated["blockedBy"]  # dependency cleared

        # List
        listing = tm.list_all()
        assert "Task 1" in listing
        assert "Task 2" in listing

        # Claim
        t3 = tm.create("Task 3")
        tm.claim(t3["id"], "agent_1")
        t3_updated = tm.get(t3["id"])
        assert t3_updated["owner"] == "agent_1"
        assert t3_updated["status"] == "in_progress"
    print("  [PASS] TaskManager")


# ==================== Test Skills ====================


def test_skill_loader():
    from skills.skill_loader import SkillLoader

    skills_dir = Path(__file__).parent.parent / "skills" / "templates"
    loader = SkillLoader(skills_dir)

    names = loader.list_skills()
    assert "react_agent" in names
    assert "multi_agent" in names
    assert "api_tool" in names
    assert "background_task" in names

    content = loader.get_content("react_agent")
    assert "<skill" in content
    assert "ReAct" in content

    assert "Error" in loader.get_content("nonexistent")

    desc = loader.get_descriptions()
    assert "react_agent" in desc
    print("  [PASS] SkillLoader")


# ==================== Test Context Manager ====================


def test_context_manager():
    from core.context_manager import ContextManager

    with tempfile.TemporaryDirectory() as tmpdir:
        cm = ContextManager(Path(tmpdir))

        messages = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
            {"role": "tool", "content": "x" * 200, "tool_name": "bash"},
            {"role": "tool", "content": "y" * 200, "tool_name": "read"},
            {"role": "tool", "content": "w" * 200, "tool_name": "edit"},
            {"role": "tool", "content": "z" * 200, "tool_name": "write"},
        ]

        # Micro compact should compress old tool results (keep last 3)
        compacted = cm.micro_compact(messages)
        assert "Previous" in compacted[2]["content"]  # oldest compressed
        assert compacted[5]["content"] == "z" * 200  # recent not compressed

        # Token estimation
        tokens = cm.estimate_tokens(messages)
        assert tokens > 0

        # Save transcript
        path = cm.save_transcript(messages)
        assert path.exists()
    print("  [PASS] ContextManager")


# ==================== Test MessageBus ====================


def test_message_bus():
    from subagents.message_bus import MessageBus, TeamConfig

    with tempfile.TemporaryDirectory() as tmpdir:
        inbox_dir = Path(tmpdir) / "inbox"
        bus = MessageBus(inbox_dir)

        bus.send("alice", "bob", "Hello Bob!")
        bus.send("alice", "bob", "Second message")

        msgs = bus.read_inbox_parsed("bob")
        assert len(msgs) == 2
        assert msgs[0]["content"] == "Hello Bob!"

        # Drain-on-read
        msgs2 = bus.read_inbox_parsed("bob")
        assert len(msgs2) == 0

        # Broadcast
        bus.broadcast("alice", "Hello team!", ["bob", "charlie"])
        assert bus.has_messages("bob")
        assert bus.has_messages("charlie")
    print("  [PASS] MessageBus")


def test_team_config():
    from subagents.message_bus import TeamConfig

    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "config.json"
        tc = TeamConfig(config_path)

        tc.add_member("alice", "coder")
        tc.add_member("bob", "tester")

        assert len(tc.list_members()) == 2
        assert tc.get_member("alice")["role"] == "coder"

        tc.update_status("alice", "idle")
        assert tc.get_member("alice")["status"] == "idle"

        tc.remove_member("bob")
        assert len(tc.list_members()) == 1
    print("  [PASS] TeamConfig")


# ==================== Test Protocols ====================


def test_protocols():
    from subagents.message_bus import MessageBus
    from subagents.protocols import ProtocolManager

    with tempfile.TemporaryDirectory() as tmpdir:
        bus = MessageBus(Path(tmpdir) / "inbox")
        pm = ProtocolManager(bus)

        req_id = pm.request_shutdown("lead", "worker")
        assert req_id in pm.shutdown_requests
        assert pm.shutdown_requests[req_id]["status"] == "pending"

        result = pm.handle_shutdown_response(req_id, approve=True)
        assert "approved" in result
        assert pm.shutdown_requests[req_id]["status"] == "approved"

        plan_id = pm.request_plan_approval("worker", "I will do X then Y")
        assert plan_id in pm.plan_requests

        pm.handle_plan_response(plan_id, approve=True, feedback="Go ahead")
        assert pm.plan_requests[plan_id]["status"] == "approved"

        pending = pm.get_pending_requests()
        assert len(pending["shutdown"]) == 0
        assert len(pending["plan"]) == 0
    print("  [PASS] Protocols")


# ==================== Test Background ====================


def test_background():
    from subagents.background import BackgroundManager
    import time

    bg = BackgroundManager(max_workers=2)

    task_id_msg = bg.run("echo hello")
    assert "started" in task_id_msg

    time.sleep(2)  # Wait for background task

    notifications = bg.drain_notifications()
    assert "hello" in notifications

    # Drain again should be empty
    assert bg.drain_notifications() == ""
    print("  [PASS] BackgroundManager")


# ==================== Test SubAgent (mock) ====================


def test_subagent_structure():
    from subagents.subagent import SubAgent
    from core.tool_registry import ToolRegistry

    registry = ToolRegistry()
    registry.register("echo", lambda text: f"echo: {text}")

    # Just test instantiation (no LLM call)
    assert SubAgent.MAX_ITERATIONS == 30
    assert SubAgent.MAX_OUTPUT == 50000
    print("  [PASS] SubAgent structure")


# ==================== Test LLM Provider Factory ====================


def test_provider_factory():
    from core.llm_provider import LLMProviderFactory, LocalProvider, OpenRouterProvider

    # Test factory registration
    provider = LLMProviderFactory.create("local", base_url="http://localhost:11434")
    assert isinstance(provider, LocalProvider)

    # Test openrouter registration
    assert "openrouter" in LLMProviderFactory._providers
    assert LLMProviderFactory._providers["openrouter"] is OpenRouterProvider

    # Test openrouter instantiation with key
    os.environ["OPENROUTER_API_KEY"] = "test-key"
    provider = LLMProviderFactory.create("openrouter")
    assert isinstance(provider, OpenRouterProvider)
    assert provider.BASE_URL == "https://openrouter.ai/api/v1"

    # Test unknown provider
    try:
        LLMProviderFactory.create("unknown")
        assert False, "Should raise ValueError"
    except ValueError as e:
        assert "openrouter" in str(e)
    print("  [PASS] LLMProviderFactory")


# ==================== Test MetaAgent structure ====================


def test_metaagent_structure():
    from metaagent.requirement_analyzer import RequirementAnalyzer
    from metaagent.architect import Architect
    from metaagent.code_generator import CodeGenerator
    from metaagent.sandbox_runner import SandboxRunner
    from metaagent.validator import Validator

    # Test classes exist and have expected methods
    assert hasattr(RequirementAnalyzer, "analyze")
    assert hasattr(RequirementAnalyzer, "generate_questions")
    assert hasattr(RequirementAnalyzer, "refine")

    assert hasattr(Architect, "design")
    assert hasattr(Architect, "generate_plan")

    assert hasattr(CodeGenerator, "generate")

    assert hasattr(SandboxRunner, "setup")
    assert hasattr(SandboxRunner, "run_syntax_check")

    assert hasattr(Validator, "validate")
    assert hasattr(Validator, "run_syntax_check")
    assert hasattr(Validator, "check_imports")
    assert hasattr(Validator, "check_structure")
    print("  [PASS] MetaAgent module structure")


# ==================== Test CLI ====================


def test_cli_imports():
    from cli import app, load_config

    config = load_config("nonexistent.yaml")
    assert config == {}

    config = load_config(str(Path(__file__).parent.parent / "config.yaml"))
    assert "providers" in config
    assert "metaagent" in config
    print("  [PASS] CLI imports")


# ==================== Run all tests ====================

if __name__ == "__main__":
    tests = [
        test_tool_registry,
        test_sandbox_manager,
        test_file_tools,
        test_todo_manager,
        test_task_manager,
        test_skill_loader,
        test_context_manager,
        test_message_bus,
        test_team_config,
        test_protocols,
        test_background,
        test_subagent_structure,
        test_provider_factory,
        test_metaagent_structure,
        test_cli_imports,
    ]

    print(f"\nRunning {len(tests)} tests...\n")
    passed = 0
    failed = 0
    errors = []

    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            failed += 1
            errors.append((test.__name__, str(e)))
            print(f"  [FAIL] {test.__name__}: {e}")

    print(f"\n{'=' * 50}")
    print(f"Results: {passed} passed, {failed} failed out of {len(tests)}")
    if errors:
        print(f"\nFailed tests:")
        for name, err in errors:
            print(f"  - {name}: {err}")
    print(f"{'=' * 50}")
