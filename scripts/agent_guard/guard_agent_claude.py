"""Adaptér strážce pro Claude Code (hooky v `.claude/settings.json`)."""

from __future__ import annotations

from typing import Any

from guard_agent_types import (
    Decision,
    Event,
    Parsed,
    as_dict,
    first_text,
    hook_parsed,
    lifecycle_event,
    with_context,
)

CLAUDE_EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def claude_edit_target(tool_input: dict[str, Any]) -> tuple[str, str]:
    """Cesta a nový text z parametrů nástroje pro úpravy."""
    path = first_text(tool_input, "file_path", "notebook_path")
    parts = [str(tool_input.get(k, "")) for k in ("new_string", "content", "new_source")]
    parts += [
        str(e.get("new_string", "")) for e in tool_input.get("edits") or [] if isinstance(e, dict)
    ]
    return path, "\n".join(parts)


class ClaudeAdapter:
    """Claude Code (hooky v `.claude/settings.json`)."""

    name = "claude"
    post_feedback = True
    config_path = ""  # hooky v .claude/settings.json slučuje rozvoz.py s cizími

    def config(self) -> dict[str, Any]:
        """Claude Code nemá vlastní soubor strážce."""
        return {}

    def parse(self, payload: dict[str, Any], event: str) -> Parsed:
        """Události nástrojů Edit/Write/Read/Skill/Bash, zhuštění a konec."""
        event = str(payload.get("hook_event_name") or event)
        tool = str(payload.get("tool_name", ""))
        tool_input = as_dict(payload.get("tool_input"))
        call_id = str(payload.get("tool_use_id", ""))
        command = str(tool_input.get("command", ""))
        events: list[Event] = []
        if tool in CLAUDE_EDIT_TOOLS:
            path, text = claude_edit_target(tool_input)
            pre = "pre_edit"
            if tool == "Write":  # text = přesně nový obsah souboru
                pre, text = "pre_write", str(tool_input.get("content", ""))
            kind = {"PreToolUse": pre, "PostToolUse": "post_edit"}.get(event)
            if kind and path:
                events.append(Event(kind, path=path, text=text))
        elif tool == "Bash":
            kind = {
                "PreToolUse": "pre_bash",
                "PostToolUse": "post_bash",
                "PostToolUseFailure": "bash_failed",
            }.get(event)
            if kind:
                events.append(Event(kind, command=command, call_id=call_id))
        elif tool == "Read" and event in ("PreToolUse", "PostToolUse"):
            kind = "pre_read" if event == "PreToolUse" else "post_read"
            events.append(Event(kind, path=str(tool_input.get("file_path", ""))))
        elif event == "PostToolUse" and tool == "Skill":
            response = payload.get("tool_response")
            if not (isinstance(response, dict) and response.get("success") is False):
                events.append(Event("post_skill", text=str(tool_input.get("skill", ""))))
        elif lifecycle := lifecycle_event(event, payload):
            events.append(lifecycle)
        return hook_parsed(payload, str(payload.get("agent_id") or ""), event, events)

    def render(self, event: str, decision: Decision) -> dict[str, Any]:
        """Výstup hooku Claude Code."""
        out: dict[str, Any] = {}
        if decision.action in ("deny", "ask"):
            out["hookSpecificOutput"] = {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision.action,
                "permissionDecisionReason": decision.reason,
            }
        elif decision.action in ("feedback", "block_stop"):
            out["decision"] = "block"
            out["reason"] = decision.reason
        return with_context(out, event, decision)
