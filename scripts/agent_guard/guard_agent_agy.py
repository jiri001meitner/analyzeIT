"""Adaptér strážce pro Antigravity CLI `agy` (hooky v `.agents/hooks.json`)."""

from __future__ import annotations

import json
import re
from functools import partial
from typing import Any

from guard_agent_types import (
    STOP_TIMEOUT,
    Decision,
    Event,
    Parsed,
    as_dict,
    command_hook,
    transcript_tail,
)

# Nástroje agy CLI 1.5.19 (ověřeno živě): read_file a edit_file/write_file
# s parametrem Path. Dokumentace Antigravity (IDE) uvádí view_file
# a *_file_content s AbsolutePath/TargetFile; ty se přijímají také.
AGY_READ_TOOLS = {"read_file", "view_file"}
AGY_EDIT_TOOLS = {
    "edit_file",
    "write_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
}
AGY_SHELL_TOOLS = {"run_command"}
# Nástroje, které zapisují celý soubor (parametr Content).
AGY_WRITE_TOOLS = {"write_file", "write_to_file"}
AGY_EXIT = re.compile(r"Command exited with code (-?\d+)")


def agy_exit_code(transcript: str, step: int) -> int | None:
    """Exit kód příkazu z transcriptu agy (PostToolUse má `error` prázdné i při selhání).

    Krok s výsledkem nástroje (`step_index` = `stepIdx` z PostToolUse, obsah
    „Command exited with code N“) agy zapíše až po PostToolUse, takže se čte
    při dalším hooku (PreInvocation, Stop). Ověřeno na agy 1.5.19.
    """
    for line in reversed(transcript_tail(transcript)):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict) or record.get("step_index") != step:
            continue
        match = AGY_EXIT.search(str(record.get("content", "")))
        if match:
            return int(match.group(1))
        return 1 if record.get("status") == "ERROR" else None
    return None


def agy_path(args: dict[str, Any]) -> str:
    """Cesta k souboru z parametrů nástroje agy."""
    for key in ("Path", "TargetFile", "AbsolutePath"):
        if args.get(key):
            return str(args[key])
    return ""


def agy_edit_text(args: dict[str, Any]) -> str:
    """Nový text z parametrů nástrojů pro úpravy Antigravity."""
    keys = ("Content", "Replacement", "CodeContent", "ReplacementContent")
    parts = [str(args[k]) for k in keys if k in args]
    parts += [
        str(c.get("ReplacementContent", ""))
        for c in args.get("ReplacementChunks") or []
        if isinstance(c, dict)
    ]
    return "\n".join(parts)


def agy_edit_kind(tool: str, args: dict[str, Any]) -> str:
    """Zápis celého souboru (pre_write), nebo úprava části (pre_edit)."""
    return "pre_write" if tool in AGY_WRITE_TOOLS and "Content" in args else "pre_edit"


def agy_text(args: dict[str, Any]) -> str:
    """Nový text úpravy; u zápisu celého souboru přesně jeho obsah."""
    return str(args["Content"]) if "Content" in args else agy_edit_text(args)


def agy_ref_exit_code(transcript: str, ref: str) -> int | None:
    """Exit kód odloženého run_command (ref = stepIdx z PostToolUse)."""
    return agy_exit_code(transcript, int(ref)) if ref.isdigit() else None


class AntigravityAdapter:
    """Antigravity CLI `agy` (hooky v `.agents/hooks.json`)."""

    name = "antigravity"
    post_feedback = False
    config_path = ".agents/hooks.json"

    def config(self) -> dict[str, Any]:
        """`.agents/hooks.json` (pojmenovaná skupina hooků)."""
        pre = "|".join(sorted(AGY_SHELL_TOOLS | AGY_EDIT_TOOLS))
        post = "|".join(sorted(AGY_SHELL_TOOLS | AGY_EDIT_TOOLS | AGY_READ_TOOLS))
        return {
            "agent-guard": {
                "PreToolUse": [{"matcher": pre, "hooks": [command_hook(self.name)]}],
                "PostToolUse": [{"matcher": post, "hooks": [command_hook(self.name)]}],
                "PreInvocation": [command_hook(self.name)],
                "Stop": [command_hook(self.name, STOP_TIMEOUT)],
            }
        }

    def parse(self, payload: dict[str, Any], event: str) -> Parsed:
        """run_command, read_file, nástroje pro úpravy, PreInvocation a Stop."""
        event = str(payload.get("hookEventName") or event)
        call = as_dict(payload.get("toolCall"))
        tool = str(call.get("name", ""))
        args = as_dict(call.get("args"))
        failed = bool(payload.get("error"))
        call_id = str(call.get("id") or f"step-{payload.get('stepIdx', '')}")
        command = str(args.get("CommandLine", ""))
        events: list[Event] = []
        if tool in AGY_SHELL_TOOLS and event == "PreToolUse":
            events.append(Event("pre_bash", command=command, call_id=call_id))
        elif tool in AGY_SHELL_TOOLS and event == "PostToolUse" and failed:
            events.append(Event("bash_failed", command=command, call_id=call_id))
        elif tool in AGY_SHELL_TOOLS and event == "PostToolUse":
            # Výsledek kroku agy zapíše do transcriptu až po tomto hooku.
            ref = str(payload.get("stepIdx", ""))
            events.append(Event("bash_pending", command=command, call_id=call_id, ref=ref))
        elif tool in AGY_EDIT_TOOLS and event == "PreToolUse":
            events.append(
                Event(agy_edit_kind(tool, args), path=agy_path(args), text=agy_text(args))
            )
        elif tool in AGY_EDIT_TOOLS and event == "PostToolUse" and not failed:
            events.append(Event("post_edit", path=agy_path(args)))
        elif tool in AGY_READ_TOOLS and event == "PostToolUse" and not failed:
            events.append(Event("post_read", path=agy_path(args)))
        elif event == "PreInvocation":
            events.append(Event("before_model"))
        elif event == "Stop":
            # agy 1.5.19 posílá continuationActive vždy false; opakovaný Stop
            # po blokaci pozná podle executionNum (0, 1, 2 …).
            events.append(
                Event(
                    "stop",
                    stop_active=bool(
                        payload.get("continuationActive") or payload.get("executionNum")
                    ),
                )
            )
        workspaces = payload.get("workspacePaths") or [""]
        cwd = str(args.get("Cwd") or payload.get("cwd") or workspaces[0])
        resolver = partial(agy_ref_exit_code, str(payload.get("transcriptPath") or ""))
        session = str(payload.get("conversationId", ""))
        return Parsed(session, "", event, cwd, tuple(events), resolver)

    def render(self, event: str, decision: Decision) -> dict[str, Any]:
        """Výstup hooku Antigravity (PreToolUse a Stop vyžadují `decision`)."""
        if event == "PreToolUse":
            action = decision.action if decision.action in ("deny", "ask") else "allow"
            out: dict[str, Any] = {"decision": action}
            reason = "\n".join(t for t in (decision.reason, decision.user_message) if t)
            if reason:
                out["reason"] = reason
            return out
        if event == "Stop":
            if decision.action == "block_stop":
                return {"decision": "continue", "reason": decision.reason}
            return {"decision": "stop"}
        text = "\n".join(t for t in (decision.context, decision.user_message) if t)
        if event in ("PreInvocation", "SessionStart") and text:
            return {"injectSteps": [{"systemMessage": {"systemMessage": text}}]}
        return {}
