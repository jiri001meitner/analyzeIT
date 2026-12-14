"""Ovladače testů adaptérů: Antigravity a Copilot CLI (formát hooků agenta)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from guard_drivers import Driver
from guard_module import guard_activity


class AntigravityDriver(Driver):
    """Formát Antigravity CLI (agy)."""

    agent = "antigravity"
    stops = 0  # executionNum: kolikátý Stop v jednom tahu (po blokacích)

    def base(self, event: str, **fields: Any) -> dict[str, Any]:
        """Společná pole události."""
        return {
            "conversationId": "a",
            "cwd": str(self.root),
            "error": "",
            "hookEventName": event,
            "transcriptPath": str(self.transcript),
            "workspacePaths": [str(self.root)],
            "modelName": "m",
            **fields,
        }

    @property
    def transcript(self) -> Path:
        """transcript_full.jsonl konverzace."""
        return self.tmp / "agy-transcript.jsonl"

    def tool(self, event: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Událost nástroje."""
        call = {"name": name, "args": args, "id": f"call_{self.step}"}
        return self.send(self.base(event, toolCall=call, stepIdx=self.step))

    def pre_bash(self, command: str) -> dict[str, Any]:
        """run_command před."""
        return self.tool("PreToolUse", "run_command", {"CommandLine": command})

    def post_bash(self, command: str, ok: bool) -> dict[str, Any]:
        """run_command po: `error` je prázdné i při selhání, exit kód zapíše
        agy do transcriptu až po PostToolUse (jako agy 1.5.19)."""
        self.tool("PostToolUse", "run_command", {"CommandLine": command})
        result = {
            "step_index": self.step,
            "type": "GENERIC",
            "status": "DONE",
            "content": f"Command exited with code {0 if ok else 1}.\n\nNo output.",
        }
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(result) + "\n")
        return self.send(self.base("PreInvocation", invocationNum=self.step))

    def edit(self, rel: str, text: str) -> dict[str, Any]:
        """edit_file před a po."""
        self.step += 1
        args = {"Path": str(self.root / rel), "Target": "x", "Replacement": text}
        out = self.tool("PreToolUse", "edit_file", args)
        if not self.denied(out):
            self.tool("PostToolUse", "edit_file", args)
        return out

    def read(self, rel: str) -> None:
        """read_file."""
        self.step += 1
        self.tool("PostToolUse", "read_file", {"Path": str(self.root / rel)})

    def stop(self, active: bool = False) -> dict[str, Any]:
        """Stop."""
        if not active:
            self.stops = 0
        fields = {"continuationActive": False, "executionNum": self.stops, "fullyIdle": True}
        self.stops += 1
        return self.send(self.base("Stop", **fields))

    def denied(self, out: dict[str, Any]) -> bool:
        """decision deny."""
        return out.get("decision") == "deny"

    def stop_blocked(self, out: dict[str, Any]) -> bool:
        """decision continue."""
        return out.get("decision") == "continue"

    def feedback(self, out: dict[str, Any]) -> str:
        """Odložená zpráva v injectSteps před dalším voláním modelu."""
        steps = out.get("injectSteps") or [{}]
        return str(steps[0].get("systemMessage", {}).get("systemMessage", ""))


class CopilotDriver(Driver):
    """Formát GitHub Copilot CLI (camelCase, událost z příkazové řádky)."""

    agent = "copilot"

    def base(self, **fields: Any) -> dict[str, Any]:
        """Společná pole události."""
        return {"sessionId": "p", "timestamp": 1, "cwd": str(self.root), **fields}

    def pre_bash(self, command: str) -> dict[str, Any]:
        """bash před; toolArgs přichází jako řetězec JSON."""
        args = json.dumps({"command": command, "step": self.step})
        return self.send(self.base(toolName="bash", toolArgs=args), "preToolUse")

    def post_bash(self, command: str, ok: bool) -> dict[str, Any]:
        """bash po; selhání je samostatná událost."""
        args = json.dumps({"command": command, "step": self.step})
        event = "postToolUse" if ok else "postToolUseFailure"
        return self.send(self.base(toolName="bash", toolArgs=args), event)

    def edit(self, rel: str, text: str) -> dict[str, Any]:
        """edit před a po."""
        args = {"path": str(self.root / rel), "old_str": "x", "new_str": text}
        out = self.send(self.base(toolName="edit", toolArgs=args), "preToolUse")
        if not self.denied(out):
            self.send(self.base(toolName="edit", toolArgs=args), "postToolUse")
        return out

    def read(self, rel: str) -> None:
        """view."""
        args = {"path": str(self.root / rel)}
        self.send(self.base(toolName="view", toolArgs=args), "postToolUse")

    def stop(self, active: bool = False) -> dict[str, Any]:
        """agentStop."""
        return self.send(self.base(stopReason="end_turn", stop_hook_active=active), "agentStop")

    def denied(self, out: dict[str, Any]) -> bool:
        """permissionDecision deny."""
        return out.get("permissionDecision") == "deny"

    def stop_blocked(self, out: dict[str, Any]) -> bool:
        """decision block."""
        return out.get("decision") == "block"

    def feedback(self, out: dict[str, Any]) -> str:
        """additionalContext."""
        return str(out.get("additionalContext", ""))


def guard_state(tmp: Path) -> dict[str, Any]:
    """Stav strážce jediné session v testu."""
    sessions = (tmp / "state" / "agent-guard").glob("*.json")
    (path,) = [p for p in sessions if p.name != guard_activity.JOURNAL]
    state: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return state
