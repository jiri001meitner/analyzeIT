"""Společný základ testů strážce: rozhodnutí hooku, session a dočasný projekt."""

from __future__ import annotations

import json
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from guard_fixtures import make_project
from guard_module import guard, guard_activity, isolate_git_env, set_env, temp_dir


def decision(out: dict[str, Any]) -> str:
    """Rozhodnutí PreToolUse z výstupu hooku."""
    return str(out.get("hookSpecificOutput", {}).get("permissionDecision", "allow"))


def denied(out: dict[str, Any]) -> bool:
    """Zamítl hook akci?"""
    return decision(out) == "deny"


def reason(out: dict[str, Any]) -> str:
    """Důvod rozhodnutí PreToolUse."""
    return str(out["hookSpecificOutput"]["permissionDecisionReason"])


class Session:
    """Pomocník, který posílá události jedné session."""

    def __init__(self, root: Path, session_id: str = "s1", agent_id: str = "") -> None:
        self.root = root
        self.session_id = session_id
        self.agent_id = agent_id
        self.counter = 0

    def send(self, event: str, **fields: Any) -> dict[str, Any]:
        """Pošle událost a vrátí výstup hooku."""
        payload = {
            "hook_event_name": event,
            "session_id": self.session_id,
            "cwd": str(fields.pop("cwd", self.root)),
            **fields,
        }
        if self.agent_id:
            payload["agent_id"] = self.agent_id
        result: dict[str, Any] = guard.run("claude", json.dumps(payload), self.root)
        return result

    def read(self, path: str | Path) -> None:
        """Agent přečte soubor nástrojem Read (relativně ke kořeni projektu)."""
        self.send("PostToolUse", tool_name="Read", tool_input={"file_path": str(self.root / path)})

    def edit(self, rel: str, new: str = "y", post: bool = True) -> dict[str, Any]:
        """Agent upraví soubor nástrojem Edit (před akcí a případně po ní)."""
        tool_input = {"file_path": str(self.root / rel), "old_string": "x", "new_string": new}
        out = self.send("PreToolUse", tool_name="Edit", tool_input=tool_input)
        if post and not denied(out):
            self.send("PostToolUse", tool_name="Edit", tool_input=tool_input)
        return out

    def skill(self, name: str, event: str = "PostToolUse", success: bool = True) -> None:
        """Agent načte skill nativně nástrojem Skill."""
        self.send(
            event,
            tool_name="Skill",
            tool_input={"skill": name},
            tool_response={"success": success, "commandName": name},
        )

    def bash(
        self,
        command: str,
        cwd: Path | None = None,
        run: bool = True,
        effect: Callable[[], None] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Agent spustí příkaz: hook před, účinek příkazu, hook po.

        S `run=False` příkaz neproběhne (zajímá jen rozhodnutí před ním).
        """
        self.counter += 1
        common = {
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_use_id": f"t{self.counter}",
            "cwd": cwd or self.root,
        }
        pre = self.send("PreToolUse", **common)
        post: dict[str, Any] = {}
        if not denied(pre) and run:
            if effect:
                effect()
            post = self.send("PostToolUse", **common)
        return pre, post

    def stop(self, active: bool = False) -> dict[str, Any]:
        """Agent končí práci."""
        return self.send("Stop", stop_hook_active=active)


class GuardCase(unittest.TestCase):
    """Společný základ: dočasný adresář, vlastní stav sessions, projekt."""

    def setUp(self) -> None:
        isolate_git_env(self)
        self.tmp = temp_dir(self)
        set_env(self, XDG_STATE_HOME=str(self.tmp / "state"))
        # Testy střídají sessions rychleji než rezerva na hrubé hodiny jádra.
        self.enterContext(mock.patch.object(guard_activity, "SLACK_NS", 0))
        self.project = make_project(self.tmp / "proj")

    def assert_denied(self, out: dict[str, Any]) -> None:
        """Hook akci zamítl."""
        self.assertEqual(decision(out), "deny", out)

    def assert_allowed(self, out: dict[str, Any]) -> None:
        """Hook akci nezamítl."""
        self.assertNotEqual(decision(out), "deny", out)
