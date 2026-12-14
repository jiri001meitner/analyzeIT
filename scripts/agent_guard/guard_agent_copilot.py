"""Adaptér strážce pro GitHub Copilot CLI (`.github/hooks/agent-guard.json`)."""

from __future__ import annotations

import hashlib
from typing import Any

from guard_agent_types import (
    GUARD_COMMAND,
    HOOK_TIMEOUT,
    STOP_TIMEOUT,
    Decision,
    Event,
    Parsed,
    as_dict,
    first_text,
)

COPILOT_EDIT_TOOLS = {"edit", "create", "str_replace_editor", "apply_patch"}


class CopilotAdapter:
    """GitHub Copilot CLI (`.github/hooks/agent-guard.json`, události v camelCase).

    Payload neobsahuje název události ani id volání: název předává příkaz
    hooku (`guard.py copilot preToolUse`), id se odvodí z parametrů nástroje.
    """

    name = "copilot"
    post_feedback = True
    config_path = ".github/hooks/agent-guard.json"
    events = ("preToolUse", "postToolUse", "postToolUseFailure", "preCompact", "agentStop")

    def config(self) -> dict[str, Any]:
        """`.github/hooks/agent-guard.json`; událost se předá v příkazu."""
        return {
            "version": 1,
            "hooks": {
                event: [
                    {
                        "type": "command",
                        "bash": f"{GUARD_COMMAND} {self.name} {event}",
                        "timeoutSec": STOP_TIMEOUT if event == "agentStop" else HOOK_TIMEOUT,
                    }
                ]
                for event in self.events
            },
        }

    def parse(self, payload: dict[str, Any], event: str) -> Parsed:
        """bash, view, nástroje pro úpravy, preCompact a agentStop."""
        tool = str(payload.get("toolName", ""))
        raw_args = payload.get("toolArgs")
        args = as_dict(raw_args)
        call_id = "copilot-" + hashlib.sha256(f"{tool}:{raw_args}".encode()).hexdigest()[:16]
        command = str(args.get("command", ""))
        path = first_text(args, "path", "file_path", "filePath")
        events: list[Event] = []
        if tool == "bash":
            kind = {
                "preToolUse": "pre_bash",
                "postToolUse": "post_bash",
                "postToolUseFailure": "bash_failed",
            }.get(event)
            if kind:
                events.append(Event(kind, command=command, call_id=call_id))
        elif tool in COPILOT_EDIT_TOOLS and path:
            text = "\n".join(str(args.get(k, "")) for k in ("new_str", "file_text", "content"))
            pre = "pre_edit"
            if tool == "create":  # text = přesně nový obsah souboru
                pre, text = "pre_write", first_text(args, "file_text", "content")
            kind = {"preToolUse": pre, "postToolUse": "post_edit"}.get(event)
            if kind:
                events.append(Event(kind, path=path, text=text))
        elif tool == "view" and event == "postToolUse" and path:
            events.append(Event("post_read", path=path))
        elif event == "preCompact":
            events.append(Event("compacted"))
        elif event == "agentStop":
            events.append(Event("stop", stop_active=bool(payload.get("stop_hook_active"))))
        return Parsed(
            str(payload.get("sessionId", "")),
            str(payload.get("agentId") or ""),
            event,
            str(payload.get("cwd") or ""),
            tuple(events),
        )

    def render(self, event: str, decision: Decision) -> dict[str, Any]:
        """Výstup hooku Copilot CLI (jeden objekt JSON)."""
        out: dict[str, Any] = {}
        if decision.action in ("deny", "ask"):
            out = {
                "permissionDecision": decision.action,
                "permissionDecisionReason": decision.reason,
            }
        elif decision.action == "feedback":
            out = {"additionalContext": decision.reason}
        elif decision.action == "block_stop":
            out = {"decision": "block", "reason": decision.reason}
        if decision.context and event != "preCompact":
            out["additionalContext"] = decision.context
        return out
