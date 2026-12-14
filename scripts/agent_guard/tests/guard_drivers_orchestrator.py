"""Ovladač testů adaptéru: nástroje orchestrátoru (lokální agenti, Ollama)."""

from __future__ import annotations

from typing import Any

from guard_drivers import Driver


class OrchestratorDriver(Driver):
    """Formát událostí, které posílá orchestrátor (`guard.py orchestrator`)."""

    agent = "orchestrator"

    def base(self, event: str, **fields: Any) -> dict[str, Any]:
        """Společná pole události."""
        return {"session": "o", "cwd": str(self.root), "event": event, **fields}

    def tool(self, event: str, tool: str, args: dict[str, Any], **fields: Any) -> dict[str, Any]:
        """Událost nástroje před ním nebo po něm."""
        return self.send(self.base(event, tool=tool, args=args, call_id=f"o{self.step}", **fields))

    def pre_bash(self, command: str) -> dict[str, Any]:
        """execute_command před."""
        return self.tool("pre_tool", "execute_command", {"command": command})

    def post_bash(self, command: str, ok: bool) -> dict[str, Any]:
        """execute_command po, s exit kódem."""
        args = {"command": command}
        return self.tool("post_tool", "execute_command", args, exit_code=0 if ok else 1)

    def edit(self, rel: str, text: str) -> dict[str, Any]:
        """edit_file před a po."""
        args = {"path": rel, "old_text": "x", "new_text": text}
        out = self.tool("pre_tool", "edit_file", args)
        if not self.denied(out):
            self.tool("post_tool", "edit_file", args)
        return out

    def read(self, rel: str) -> None:
        """read_file."""
        self.tool("post_tool", "read_file", {"path": rel})

    def stop(self, active: bool = False) -> dict[str, Any]:
        """Konec smyčky nástrojů."""
        return self.send(self.base("stop", stop_active=active))

    def denied(self, out: dict[str, Any]) -> bool:
        """decision deny."""
        return out.get("decision") == "deny"

    def stop_blocked(self, out: dict[str, Any]) -> bool:
        """decision block."""
        return out.get("decision") == "block"

    def feedback(self, out: dict[str, Any]) -> str:
        """Zpětná vazba po nástroji."""
        return str(out.get("feedback", ""))
