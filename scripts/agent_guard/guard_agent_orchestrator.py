"""Adaptér strážce pro lokální agenty orchestrátoru (`~/bin/orchestrator_go`).

Orchestrátor spouští Claude Code, Codex a agy s jejich vlastními hooky.
Lokální modely (Ollama) ale pracují přes nástroje orchestrátoru
(`read_file`, `write_file`, `edit_file`, `delete_file`, `execute_command`),
které žádné hooky agenta nemají. Orchestrátor proto volá strážce sám:
před a po každém nástroji, na konci smyčky nástrojů a při ořezu kontextu.

Formát události (JSON na stdin, `guard.py orchestrator`):
    {"session": "...", "cwd": "...", "event": "pre_tool|post_tool|stop|compacted",
     "tool": "...", "args": {...}, "call_id": "...", "exit_code": 0,
     "stop_active": false, "agent": "executor"}
Výstup: {"decision": "allow|deny|block", "reason", "feedback", "context",
"user_message"}. Orchestrátor se uživatele zeptat neumí, `ask` je zamítnutí.
"""

from __future__ import annotations

from typing import Any

from guard_agent_types import (
    GUARD_COMMAND,
    HOOK_TIMEOUT,
    STOP_TIMEOUT,
    Decision,
    Event,
    Parsed,
    as_dict,
)

WRITE_TOOLS = {"write_file"}
EDIT_TOOLS = {"edit_file", "delete_file"}
BASH_TOOLS = {"execute_command"}
READ_TOOLS = {"read_file"}


class OrchestratorAdapter:
    """Nástroje orchestrátoru (`.orchestrator-hooks.json`)."""

    name = "orchestrator"
    post_feedback = True
    config_path = ".orchestrator-hooks.json"

    def config(self) -> dict[str, Any]:
        """`.orchestrator-hooks.json`: příkaz strážce a časové limity."""
        return {
            "version": 1,
            "command": f"{GUARD_COMMAND} {self.name}",
            "timeout": HOOK_TIMEOUT,
            "stop_timeout": STOP_TIMEOUT,
        }

    def parse(self, payload: dict[str, Any], event: str) -> Parsed:
        """Událost orchestrátoru na normalizované události jádra."""
        event = event or str(payload.get("event", ""))
        tool = str(payload.get("tool", ""))
        args = as_dict(payload.get("args"))
        path = str(args.get("path", ""))
        command = str(args.get("command", ""))
        call_id = str(payload.get("call_id", ""))
        events: list[Event] = []
        if event == "pre_tool":
            if tool in WRITE_TOOLS and path:
                events.append(Event("pre_write", path=path, text=str(args.get("content", ""))))
            elif tool in EDIT_TOOLS and path:
                events.append(Event("pre_edit", path=path, text=str(args.get("new_text", ""))))
            elif tool in BASH_TOOLS:
                events.append(Event("pre_bash", command=command, call_id=call_id))
        elif event == "post_tool":
            if tool in READ_TOOLS and path:
                events.append(Event("post_read", path=path))
            elif tool in WRITE_TOOLS | EDIT_TOOLS and path:
                events.append(Event("post_edit", path=path))
            elif tool in BASH_TOOLS:
                kind = "post_bash" if payload.get("exit_code") == 0 else "bash_failed"
                events.append(Event(kind, command=command, call_id=call_id))
        elif event == "compacted":
            events.append(Event("compacted"))
        elif event == "stop":
            events.append(Event("stop", stop_active=bool(payload.get("stop_active"))))
        return Parsed(
            str(payload.get("session", "")),
            str(payload.get("agent") or ""),
            event,
            str(payload.get("cwd") or ""),
            tuple(events),
        )

    def render(self, event: str, decision: Decision) -> dict[str, Any]:
        """Výstup pro orchestrátor (jeden objekt JSON)."""
        out: dict[str, Any] = {"decision": "allow"}
        if decision.action in ("deny", "ask"):
            out = {"decision": "deny", "reason": decision.reason}
        elif decision.action == "feedback":
            out["feedback"] = decision.reason
        elif decision.action == "block_stop" and event == "stop":
            out = {"decision": "block", "reason": decision.reason}
        if decision.context:
            out["context"] = decision.context
        if decision.user_message:
            out["user_message"] = decision.user_message
        return out
