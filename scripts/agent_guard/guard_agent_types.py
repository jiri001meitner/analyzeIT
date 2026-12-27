"""Normalizované události a rozhodnutí strážce, společné pro adaptéry agentů.

Každý agent posílá události hooků ve vlastním formátu. Adaptér
(`guard_agent_*.py`) ho převede na `Event` a rozhodnutí jádra `Decision`
zpět na výstup, kterému agent rozumí. Politika je jen v jádru.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

TRANSCRIPT_TAIL = 4 * 1024 * 1024


@dataclass
class Decision:
    """Výsledek vyhodnocení události, nezávislý na agentovi."""

    action: str = "allow"  # allow | deny | ask | feedback | block_stop
    reason: str = ""
    user_message: str = ""
    context: str = ""


@dataclass(frozen=True)
class Event:
    """Normalizovaná událost agenta.

    kind: pre_edit, pre_write, pre_bash, pre_read, post_read, post_skill, post_edit,
    post_bash, bash_failed, bash_pending, compacted, stop, before_model.
    pre_write: zápis celého souboru, `text` je jeho nový obsah.
    bash_pending: příkaz doběhl, ale agent jeho výsledek zná až později
    (ref = odkaz pro `Parsed.exit_code` některého z dalších hooků).
    post_read s `ref`: čtení zjištěné z transcriptu, jádro ho započítá jednou.
    """

    kind: str
    path: str = ""
    text: str = ""
    command: str = ""
    call_id: str = ""
    stop_active: bool = False
    ref: str = ""


@dataclass(frozen=True)
class Parsed:
    """Událost hooku převedená adaptérem."""

    session: str
    agent: str
    event: str
    cwd: str
    events: tuple[Event, ...]
    # Exit kód odloženého příkazu podle ref (bash_pending), zná-li ho agent
    # v této události; None = agent odložené příkazy nemá.
    exit_code: Callable[[str], int | None] | None = None


class Adapter(Protocol):
    """Překlad formátu jednoho agenta."""

    name: str
    # Umí agent po nástroji předat modelu zpětnou vazbu? Když ne, jádro ji
    # odloží a předá před dalším voláním modelu (událost before_model).
    post_feedback: bool
    # Soubor s hooky v repozitáři; prázdný = spravuje se jinak (Claude Code).
    config_path: str

    def config(self) -> dict[str, Any]:
        """Obsah `config_path`: hooky, které volají strážce s tímto adaptérem."""

    def parse(self, payload: dict[str, Any], event: str) -> Parsed:
        """Převede událost agenta (event z příkazové řádky, je-li) na normalizované."""

    def render(self, event: str, decision: Decision) -> dict[str, Any]:
        """Převede rozhodnutí jádra na výstup hooku agenta."""


# Příkaz hooku: strážce z kořene gitu (hooky se spouští v pracovním adresáři agenta).
GUARD_COMMAND = 'python3 "$(git rev-parse --show-toplevel)/scripts/agent_guard/guard.py"'
HOOK_TIMEOUT = 20
STOP_TIMEOUT = 60


def command_hook(agent: str, timeout: int = HOOK_TIMEOUT) -> dict[str, Any]:
    """Obsluha hooku ve formátu Codexu a Antigravity."""
    return {"type": "command", "command": f"{GUARD_COMMAND} {agent}", "timeout": timeout}


def as_dict(value: Any) -> dict[str, Any]:
    """Slovník z hodnoty, která může být i JSON v řetězci."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return {}
    return value if isinstance(value, dict) else {}


def first_text(data: dict[str, Any], *keys: str) -> str:
    """Hodnota prvního neprázdného klíče jako text."""
    return next((str(data[k]) for k in keys if data.get(k)), "")


def transcript_tail(transcript: str) -> list[str]:
    """Řádky z konce transcriptu agenta (celý se nečte)."""
    try:
        with Path(transcript).open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - TRANSCRIPT_TAIL))
            return handle.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []


def lifecycle_event(event: str, payload: dict[str, Any]) -> Event | None:
    """Zhuštění kontextu a konec práce (formát Claude Code a Codexu)."""
    if event == "SessionStart" and payload.get("source") == "compact":
        return Event("compacted")
    if event == "Stop":
        return Event("stop", stop_active=bool(payload.get("stop_hook_active")))
    return None


def hook_parsed(payload: dict[str, Any], agent: str, event: str, events: list[Event]) -> Parsed:
    """Parsed z payloadu ve formátu Claude Code a Codexu."""
    return Parsed(
        str(payload.get("session_id", "")),
        agent,
        event,
        str(payload.get("cwd") or ""),
        tuple(events),
    )


def with_context(out: dict[str, Any], event: str, decision: Decision) -> dict[str, Any]:
    """Doplní výstup hooku (Claude Code, Codex) o kontext a zprávu uživateli."""
    if decision.context:
        out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": decision.context}
    if decision.user_message:
        out["systemMessage"] = decision.user_message
    return out
