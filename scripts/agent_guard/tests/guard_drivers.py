"""Ovladače testů adaptérů: Claude Code a Codex (formát hooků agenta)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from guard_module import guard


class Driver:
    """Posílá normalizované akce ve formátu jednoho agenta a čte jeho výstup."""

    agent = ""

    def __init__(self, root: Path, tmp: Path) -> None:
        self.root = root
        self.tmp = tmp
        self.step = 0

    def send(self, payload: dict[str, Any], event: str = "") -> dict[str, Any]:
        """Pošle událost hooku přes vstup jádra `guard.run`."""
        result: dict[str, Any] = guard.run(self.agent, json.dumps(payload), self.root, event)
        return result

    def bash(self, command: str, ok: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
        """Příkaz v shellu: výstup hooku před ním a po něm."""
        self.step += 1
        return self.pre_bash(command), self.post_bash(command, ok)

    # Vlastní formát agenta -------------------------------------------------

    def pre_bash(self, command: str) -> dict[str, Any]:
        """Hook před příkazem."""
        raise NotImplementedError

    def post_bash(self, command: str, ok: bool) -> dict[str, Any]:
        """Hook po příkazu."""
        raise NotImplementedError

    def edit(self, rel: str, text: str) -> dict[str, Any]:
        """Hook před úpravou souboru nástrojem agenta (a po ní)."""
        raise NotImplementedError

    def read(self, rel: str) -> None:
        """Agent přečetl soubor nástrojem pro čtení (nebo shellem, nemá-li ho)."""
        raise NotImplementedError

    def stop(self, active: bool = False) -> dict[str, Any]:
        """Hook konce práce."""
        raise NotImplementedError

    def denied(self, out: dict[str, Any]) -> bool:
        """Zamítl hook akci?"""
        raise NotImplementedError

    def stop_blocked(self, out: dict[str, Any]) -> bool:
        """Zablokoval hook konec práce?"""
        raise NotImplementedError

    def feedback(self, out: dict[str, Any]) -> str:
        """Zpětná vazba modelu po nástroji (u Antigravity až před voláním modelu)."""
        raise NotImplementedError


class ClaudeDriver(Driver):
    """Formát Claude Code."""

    agent = "claude"

    def base(self, event: str, **fields: Any) -> dict[str, Any]:
        """Společná pole události."""
        return {"hook_event_name": event, "session_id": "s", "cwd": str(self.root), **fields}

    def pre_bash(self, command: str) -> dict[str, Any]:
        """Hook před příkazem."""
        tool = {"tool_name": "Bash", "tool_input": {"command": command}}
        return self.send(self.base("PreToolUse", tool_use_id=f"t{self.step}", **tool))

    def post_bash(self, command: str, ok: bool) -> dict[str, Any]:
        """Hook po příkazu."""
        event = "PostToolUse" if ok else "PostToolUseFailure"
        tool = {"tool_name": "Bash", "tool_input": {"command": command}}
        return self.send(self.base(event, tool_use_id=f"t{self.step}", **tool))

    def edit(self, rel: str, text: str) -> dict[str, Any]:
        """Edit před a po."""
        tool_input = {"file_path": str(self.root / rel), "old_string": "x", "new_string": text}
        tool = {"tool_name": "Edit", "tool_input": tool_input}
        out = self.send(self.base("PreToolUse", **tool))
        if not self.denied(out):
            self.send(self.base("PostToolUse", **tool))
        return out

    def read(self, rel: str) -> None:
        """Nástroj Read."""
        tool = {"tool_name": "Read", "tool_input": {"file_path": str(self.root / rel)}}
        self.send(self.base("PostToolUse", **tool))

    def stop(self, active: bool = False) -> dict[str, Any]:
        """Událost Stop."""
        return self.send(self.base("Stop", stop_hook_active=active))

    def denied(self, out: dict[str, Any]) -> bool:
        """permissionDecision deny."""
        return bool(out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny")

    def stop_blocked(self, out: dict[str, Any]) -> bool:
        """decision block."""
        return out.get("decision") == "block"

    def feedback(self, out: dict[str, Any]) -> str:
        """reason u decision block."""
        return str(out.get("reason", ""))


class CodexDriver(ClaudeDriver):
    """Formát Codex CLI: Bash, apply_patch, exit kód jen v transcriptu."""

    agent = "codex"

    def __init__(self, root: Path, tmp: Path) -> None:
        super().__init__(root, tmp)
        self.transcript = tmp / "rollout.jsonl"
        self.transcript.write_text("", encoding="utf-8")

    def base(self, event: str, **fields: Any) -> dict[str, Any]:
        """Společná pole události Codexu."""
        return {
            "session_id": "c",
            "turn_id": "turn",
            "transcript_path": str(self.transcript),
            "cwd": str(self.root),
            "hook_event_name": event,
            "model": "m",
            "permission_mode": "bypassPermissions",
            **fields,
        }

    def post_bash(self, command: str, ok: bool) -> dict[str, Any]:
        """Codex zapíše exit kód do transcriptu, PostToolUse přijde i po selhání."""
        item = {"type": "CommandExecution", "id": f"t{self.step}", "exit_code": 0 if ok else 2}
        record = {"type": "event_msg", "payload": {"type": "item_completed", "item": item}}
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        tool = {"tool_name": "Bash", "tool_input": {"command": command}, "tool_response": "x\n"}
        return self.send(self.base("PostToolUse", tool_use_id=f"t{self.step}", **tool))

    def edit(self, rel: str, text: str) -> dict[str, Any]:
        """apply_patch před a po."""
        patch = f"*** Begin Patch\n*** Update File: {rel}\n@@\n-x\n+{text}\n*** End Patch"
        tool = {"tool_name": "apply_patch", "tool_input": {"command": patch}}
        out = self.send(self.base("PreToolUse", tool_use_id="p", **tool))
        if not self.denied(out):
            self.send(self.base("PostToolUse", tool_use_id="p", **tool))
        return out

    def read(self, rel: str) -> None:
        """Codex nemá nástroj pro čtení, čte shellem."""
        self.bash(f"cat {rel}")

    def feedback(self, out: dict[str, Any]) -> str:
        """additionalContext (decision block by v Codexu nahradil výstup příkazu)."""
        return str(out.get("hookSpecificOutput", {}).get("additionalContext", ""))
