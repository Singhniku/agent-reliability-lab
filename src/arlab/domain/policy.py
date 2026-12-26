"""Loader for the written policy an agent is given."""

from __future__ import annotations

from pathlib import Path

_POLICY_PATH = Path(__file__).with_name("policy.md")

#: The text of ``policy.md``, read once at import.
POLICY_TEXT: str = _POLICY_PATH.read_text(encoding="utf-8")
