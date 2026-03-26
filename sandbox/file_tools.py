"""s02 — File tools with sandbox path restriction."""

import subprocess
from pathlib import Path


MAX_OUTPUT_CHARS = 50000
MAX_FILE_SIZE = 10_000_000  # 10MB


def safe_path(p: str, sandbox_dir: Path) -> Path:
    path = (sandbox_dir / p).resolve()
    if not path.is_relative_to(sandbox_dir.resolve()):
        raise ValueError(f"Path escapes workspace: {p}")
    return path


def run_read(path: str, sandbox_dir: Path, limit: int | None = None) -> str:
    fp = safe_path(path, sandbox_dir)
    if not fp.exists():
        return f"Error: File not found: {path}"
    if fp.stat().st_size > MAX_FILE_SIZE:
        return f"Error: File too large ({fp.stat().st_size} bytes)"
    text = fp.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    if limit and limit < len(lines):
        lines = lines[:limit]
    return "\n".join(lines)[:MAX_OUTPUT_CHARS]


def run_write(path: str, content: str, sandbox_dir: Path) -> str:
    fp = safe_path(path, sandbox_dir)
    fp.parent.mkdir(parents=True, exist_ok=True)
    if len(content.encode("utf-8")) > MAX_FILE_SIZE:
        return f"Error: Content too large ({len(content.encode('utf-8'))} bytes)"
    fp.write_text(content, encoding="utf-8")
    return f"Written {len(content)} chars to {path}"


def run_edit(path: str, old_text: str, new_text: str, sandbox_dir: Path) -> str:
    fp = safe_path(path, sandbox_dir)
    if not fp.exists():
        return f"Error: File not found: {path}"
    text = fp.read_text(encoding="utf-8")
    if old_text not in text:
        return f"Error: old_text not found in {path}"
    count = text.count(old_text)
    if count > 1:
        return f"Error: old_text found {count} times in {path}. Be more specific."
    new_content = text.replace(old_text, new_text, 1)
    fp.write_text(new_content, encoding="utf-8")
    return f"Edited {path}: replaced {len(old_text)} chars with {len(new_text)} chars"


def run_bash(command: str, sandbox_dir: Path | None = None, timeout: int = 300) -> str:
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=sandbox_dir,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (result.stdout + result.stderr).strip()
        if len(output) > MAX_OUTPUT_CHARS:
            output = output[:MAX_OUTPUT_CHARS] + "\n... (truncated)"
        if result.returncode != 0 and not output:
            output = f"Command exited with code {result.returncode}"
        return output
    except subprocess.TimeoutExpired:
        return f"Error: Command timed out after {timeout}s"
    except Exception as e:
        return f"Error: {e}"
