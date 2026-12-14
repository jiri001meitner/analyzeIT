"""Adaptéry agentů pro strážce skillů.

Každý agent posílá události hooků ve vlastním formátu. Adaptér ho převede na
normalizované události `Event` a rozhodnutí jádra `Decision` zpět na výstup,
kterému agent rozumí. Politika (co se smí, co chybí) je jen v jádru
(`guard_session.py`), adaptér jen překládá formát. Přidání agenta = nový
modul `guard_agent_<agent>.py` s třídou s `parse` a `render` a záznam
v `ADAPTERS`.

Ověřené formáty (zachycené z reálného běhu): Claude Code, Codex CLI 0.172,
Antigravity CLI 1.5 (SessionStart, PreInvocation, Stop). Události nástrojů
Antigravity a celé Copilot CLI jsou podle dokumentace (README strážce).
"""

from __future__ import annotations

import json

from guard_agent_agy import AntigravityAdapter
from guard_agent_claude import ClaudeAdapter
from guard_agent_codex import CodexAdapter
from guard_agent_copilot import CopilotAdapter
from guard_agent_orchestrator import OrchestratorAdapter
from guard_agent_types import Adapter

ADAPTERS: dict[str, Adapter] = {
    a.name: a
    for a in (
        ClaudeAdapter(),
        CodexAdapter(),
        AntigravityAdapter(),
        CopilotAdapter(),
        OrchestratorAdapter(),
    )
}


def config_text(adapter: Adapter) -> str:
    """Obsah souboru s hooky adaptéru, jak leží v repozitáři (generuje rozvoz.py)."""
    return json.dumps(adapter.config(), ensure_ascii=False, indent=2) + "\n"
