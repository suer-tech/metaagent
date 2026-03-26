"""s05 — Skill loading: two-layer knowledge injection."""

from __future__ import annotations
from pathlib import Path


class SkillLoader:
    def __init__(self, skills_dir: Path):
        self.skills_dir = Path(skills_dir)
        self.skills: dict[str, dict] = {}
        self._load_skills()

    def _load_skills(self) -> None:
        self.skills.clear()
        if not self.skills_dir.exists():
            return
        for f in sorted(self.skills_dir.rglob("SKILL.md")):
            text = f.read_text(encoding="utf-8")
            meta, body = self._parse_frontmatter(text)
            name = meta.get("name", f.parent.name)
            self.skills[name] = {"meta": meta, "body": body, "path": str(f)}

    def _parse_frontmatter(self, text: str) -> tuple[dict, str]:
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) >= 3:
                import yaml

                try:
                    meta = yaml.safe_load(parts[1]) or {}
                except Exception:
                    meta = {}
                return meta, parts[2].strip()
        return {}, text

    def get_descriptions(self) -> str:
        if not self.skills:
            return "No skills available."
        lines = []
        for name, skill in self.skills.items():
            desc = skill["meta"].get("description", "")
            lines.append(f"  - {name}: {desc}")
        return "\n".join(lines)

    def get_content(self, name: str) -> str:
        skill = self.skills.get(name)
        if not skill:
            available = ", ".join(self.skills.keys())
            return f"Error: Unknown skill '{name}'. Available: {available}"
        return f'<skill name="{name}">\n{skill["body"]}\n</skill>'

    def list_skills(self) -> list[str]:
        return list(self.skills.keys())

    def reload(self) -> None:
        self._load_skills()
