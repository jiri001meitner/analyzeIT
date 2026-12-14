"""Adaptér strážce pro Codex CLI (hooky v `.codex/hooks.json`)."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import unquote, urlparse

from guard_agent_types import (
    STOP_TIMEOUT,
    Decision,
    Event,
    Parsed,
    as_dict,
    command_hook,
    hook_parsed,
    lifecycle_event,
    transcript_tail,
    with_context,
)

PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$|^\*\*\* Move to: (.+)$")


def patch_files(patch: str) -> list[tuple[str, str]]:
    """Soubory z patche apply_patch a přidané řádky každého z nich."""
    files: list[tuple[str, list[str]]] = []
    for line in patch.splitlines():
        match = PATCH_FILE.match(line)
        if match:
            files.append((match.group(1) or match.group(2), []))
        elif files and line.startswith("+"):
            files[-1][1].append(line[1:])
    return [(path, "\n".join(lines)) for path, lines in files]


def codex_exit_code(transcript: str, call_id: str) -> int | None:
    """Exit kód příkazu z transcriptu Codexu (PostToolUse ho neobsahuje).

    Codex zapíše `item_completed` s položkou CommandExecution (id = tool_use_id)
    před spuštěním PostToolUse. Čte se jen konec souboru.
    """
    for line in reversed(transcript_tail(transcript)):
        if call_id not in line:
            continue
        try:
            item = json.loads(line).get("payload", {}).get("item", {})
        except (json.JSONDecodeError, AttributeError):
            continue
        if isinstance(item, dict) and item.get("id") == call_id and "exit_code" in item:
            code = item["exit_code"]
            return code if isinstance(code, int) else None
    return None


def codex_image_views(transcript: str) -> list[Event]:
    """Obrázky otevřené nástrojem view_image jako čtení souboru.

    Hook pro view_image Codex nevolá (ani uvnitř `exec` v code mode), v
    transcriptu ale zůstane položka `ImageView` s cestou `file://…`. Čte se
    při každém hooku; `ref` (id položky) zajistí, že jádro každé otevření
    započítá jen jednou, a ne znovu s novějším pořadím.
    """
    events: list[Event] = []
    for line in transcript_tail(transcript):
        if '"ImageView"' not in line:
            continue
        try:
            item = json.loads(line).get("payload", {}).get("item", {})
        except (json.JSONDecodeError, AttributeError):
            continue
        if not isinstance(item, dict) or item.get("type") != "ImageView":
            continue
        path, ref = str(item.get("path") or ""), str(item.get("id") or "")
        if path.startswith("file://"):
            path = unquote(urlparse(path).path)
        if path and ref:
            events.append(Event("post_read", path=path, ref=ref))
    return events


class CodexAdapter:
    """Codex CLI (hooky v `.codex/hooks.json`, formát podobný Claude Code)."""

    name = "codex"
    post_feedback = True
    config_path = ".codex/hooks.json"

    def config(self) -> dict[str, Any]:
        """`.codex/hooks.json`; projektové hooky musí uživatel v Codexu schválit (/hooks)."""
        tools = "^(Bash|apply_patch)$"
        return {
            "description": "Strážce skillů (scripts/agent_guard/README.md), stejný pro agenty.",
            "hooks": {
                "PreToolUse": [{"matcher": tools, "hooks": [command_hook(self.name)]}],
                "PostToolUse": [{"matcher": tools, "hooks": [command_hook(self.name)]}],
                "SessionStart": [{"hooks": [command_hook(self.name)]}],
                "Stop": [{"hooks": [command_hook(self.name, STOP_TIMEOUT)]}],
            },
        }

    def parse(self, payload: dict[str, Any], event: str) -> Parsed:
        """Bash a apply_patch; čtení skillů jde přes shell, obrázků přes view_image."""
        event = str(payload.get("hook_event_name") or event)
        tool = str(payload.get("tool_name", ""))
        tool_input = as_dict(payload.get("tool_input"))
        command = str(tool_input.get("command", ""))
        call_id = str(payload.get("tool_use_id", ""))
        transcript = str(payload.get("transcript_path") or "")
        events: list[Event] = codex_image_views(transcript) if transcript else []
        if tool == "apply_patch" and event in ("PreToolUse", "PostToolUse"):
            kind = "pre_edit" if event == "PreToolUse" else "post_edit"
            events += [Event(kind, path=p, text=t) for p, t in patch_files(command)]
        elif tool == "Bash" and event == "PreToolUse":
            events.append(Event("pre_bash", command=command, call_id=call_id))
        elif tool == "Bash" and event == "PostToolUse":
            code = codex_exit_code(transcript, call_id)
            kind = "bash_failed" if code not in (0, None) else "post_bash"
            events.append(Event(kind, command=command, call_id=call_id))
        elif lifecycle := lifecycle_event(event, payload):
            events.append(lifecycle)
        return hook_parsed(payload, "", event, events)

    def render(self, event: str, decision: Decision) -> dict[str, Any]:
        """Výstup hooku Codexu; `ask` Codex nepodporuje, proto se zamítne."""
        out: dict[str, Any] = {}
        if decision.action in ("deny", "ask"):
            reason = decision.reason
            if decision.action == "ask":
                reason = "Akce vyžaduje souhlas uživatele; zeptej se ho. " + reason
            out["hookSpecificOutput"] = {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        elif decision.action == "feedback":
            out["hookSpecificOutput"] = {
                "hookEventName": "PostToolUse",
                "additionalContext": decision.reason,
            }
        elif decision.action == "block_stop":
            out = {"decision": "block", "reason": decision.reason}
        return with_context(out, event, decision)
