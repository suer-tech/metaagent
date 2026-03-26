"""s09 — Message bus with JSONL inbox files."""

from __future__ import annotations
import json
import time
from pathlib import Path


class MessageBus:
    def __init__(self, inbox_dir: Path):
        self.dir = Path(inbox_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    def send(
        self,
        sender: str,
        to: str,
        content: str,
        msg_type: str = "message",
        extra: dict | None = None,
    ) -> None:
        msg = {
            "type": msg_type,
            "from": sender,
            "content": content,
            "timestamp": time.time(),
        }
        if extra:
            msg.update(extra)
        path = self.dir / f"{to}.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")

    def read_inbox(self, name: str) -> str:
        path = self.dir / f"{name}.jsonl"
        if not path.exists():
            return "[]"
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return "[]"
        path.write_text("", encoding="utf-8")
        return text

    def read_inbox_parsed(self, name: str) -> list[dict]:
        path = self.dir / f"{name}.jsonl"
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return []
        path.write_text("", encoding="utf-8")
        msgs = []
        for line in text.splitlines():
            if line.strip():
                try:
                    msgs.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return msgs

    def broadcast(
        self, sender: str, content: str, members: list[str], msg_type: str = "broadcast"
    ) -> None:
        for member in members:
            if member != sender:
                self.send(sender, member, content, msg_type)

    def list_inboxes(self) -> list[str]:
        return [f.stem for f in self.dir.glob("*.jsonl")]

    def has_messages(self, name: str) -> bool:
        path = self.dir / f"{name}.jsonl"
        if not path.exists():
            return False
        return path.stat().st_size > 0


class TeamConfig:
    def __init__(self, config_path: Path):
        self.path = Path(config_path)
        self.data: dict = {"members": []}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.data = {"members": []}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False))

    def add_member(self, name: str, role: str = "") -> dict:
        member = {"name": name, "role": role, "status": "working"}
        self.data["members"].append(member)
        self.save()
        return member

    def remove_member(self, name: str) -> None:
        self.data["members"] = [m for m in self.data["members"] if m["name"] != name]
        self.save()

    def update_status(self, name: str, status: str) -> None:
        for m in self.data["members"]:
            if m["name"] == name:
                m["status"] = status
                break
        self.save()

    def get_member(self, name: str) -> dict | None:
        for m in self.data["members"]:
            if m["name"] == name:
                return m
        return None

    def list_members(self) -> list[dict]:
        return self.data.get("members", [])
