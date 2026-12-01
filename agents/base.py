"""Base agent abstraction with optional sanitized LLM hook and deterministic fallback."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Generic, TypeVar

TInput = TypeVar("TInput")
TOutput = TypeVar("TOutput")


class BaseAgent(ABC, Generic[TInput, TOutput]):
    """Abstract base class ensuring every agent runs deterministically offline."""

    name: str = "BaseAgent"

    def __init__(self, use_llm: bool = False) -> None:
        self.use_llm = use_llm

    @abstractmethod
    def run_deterministic(self, payload: TInput) -> tuple[TOutput, str]:
        """Execute deterministic rule-based reasoning (always available offline)."""

    def _try_optional_gemini_summary(self, prompt: str, max_chars: int = 260) -> str | None:
        """Optionally enrich plain-language summary via Gemini REST if GEMINI_API_KEY is set.

        Strictly parses JSON response field `summary` with length/character sanitization,
        never executes returned text, and silently falls back to deterministic text on any error.
        """
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not self.use_llm or not api_key or api_key == "MY_GEMINI_API_KEY":
            return None

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-4-hydrogen:generateContent?key={api_key}"
        )
        body = json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                },
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "resq-sight"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = (
                raw.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            parsed = json.loads(text)
            summary = str(parsed.get("summary", "")).strip()
            if not summary or "<" in summary or ">" in summary:
                return None
            return summary[:max_chars]
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError):
            return None

    def run(self, payload: TInput) -> tuple[TOutput, str, str]:
        """Execute agent and return (output, reasoning, mode)."""
        output, reasoning = self.run_deterministic(payload)
        return output, reasoning, "deterministic_rule_engine"
