"""s02 — Sandbox manager for isolated agent execution."""

import shutil
from pathlib import Path


class SandboxManager:
    def __init__(self, base_dir: str | Path = "./agents_registry"):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def create(self, name: str) -> Path:
        path = self.base_dir / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def destroy(self, name: str) -> None:
        path = self.base_dir / name
        if path.exists() and path.is_relative_to(self.base_dir):
            shutil.rmtree(path)

    def get_path(self, name: str) -> Path:
        path = self.base_dir / name
        if not path.exists():
            raise FileNotFoundError(f"Sandbox '{name}' not found")
        return path

    def list_sandboxes(self) -> list[str]:
        return [
            d.name
            for d in self.base_dir.iterdir()
            if d.is_dir() and not d.name.startswith(".")
        ]

    def exists(self, name: str) -> bool:
        return (self.base_dir / name).exists()

    def validate_path(self, sandbox_name: str, path: str) -> Path:
        sandbox_dir = self.get_path(sandbox_name)
        resolved = (sandbox_dir / path).resolve()
        if not resolved.is_relative_to(sandbox_dir.resolve()):
            raise ValueError(f"Path escapes sandbox: {path}")
        return resolved
