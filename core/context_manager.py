"""s06 — Context compression: micro / auto / manual compaction."""

from __future__ import annotations
import json
import time
from pathlib import Path
from typing import Optional

from core.llm_provider import BaseLLMProvider


class ContextManager:
    KEEP_RECENT = 3
    TOKEN_THRESHOLD = 50000

    def __init__(self, transcripts_dir: Path | None = None):
        self.transcripts_dir = (
            Path(transcripts_dir) if transcripts_dir else Path(".transcripts")
        )
        self.transcripts_dir.mkdir(parents=True, exist_ok=True)

    def micro_compact(self, messages: list[dict]) -> list[dict]:
        tool_results = []
        for i, msg in enumerate(messages):
            if msg.get("role") == "tool":
                tool_results.append((i, msg))

        if len(tool_results) <= self.KEEP_RECENT:
            return messages

        for idx, (i, msg) in enumerate(tool_results[: -self.KEEP_RECENT]):
            content = msg.get("content", "")
            if len(content) > 100:
                tool_name = msg.get("tool_name", "unknown")
                messages[i] = {
                    **msg,
                    "content": f"[Previous: used {tool_name}]",
                }

        return messages

    def auto_compact(
        self, messages: list[dict], provider: BaseLLMProvider, model: str = ""
    ) -> list[dict]:
        self.save_transcript(messages)

        summary = self._summarize(messages, provider, model)
        return [
            {"role": "user", "content": f"[Compressed]\n\n{summary}"},
            {"role": "assistant", "content": "Understood. Continuing."},
        ]

    def manual_compact(
        self, messages: list[dict], provider: BaseLLMProvider, model: str = ""
    ) -> list[dict]:
        return self.auto_compact(messages, provider, model)

    def estimate_tokens(self, messages: list[dict]) -> int:
        total = 0
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, str):
                total += len(content) // 4
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict):
                        total += len(str(part.get("content", ""))) // 4
                    elif isinstance(part, str):
                        total += len(part) // 4
        return total

    def save_transcript(self, messages: list[dict]) -> Path:
        timestamp = int(time.time())
        path = self.transcripts_dir / f"transcript_{timestamp}.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for msg in messages:
                f.write(json.dumps(msg, default=str, ensure_ascii=False) + "\n")
        return path

    def should_compact(self, messages: list[dict]) -> bool:
        return self.estimate_tokens(messages) > self.TOKEN_THRESHOLD

    def _summarize(
        self, messages: list[dict], provider: BaseLLMProvider, model: str
    ) -> str:
        text = json.dumps(messages, default=str, ensure_ascii=False)[:80000]
        response = provider.chat(
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Summarize this conversation for continuity. "
                        "Preserve key decisions, current state, and what needs to be done next.\n\n"
                        + text
                    ),
                }
            ],
            model=model,
            max_tokens=2000,
        )
        return response.content
