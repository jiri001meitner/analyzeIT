#!/usr/bin/env python3
"""Strážce skillů: vynutí načtení skillu před akcí a ověření před koncem práce.

Pravidla nejsou v kódu. Každý `skills/<nazev>/SKILL.md` je má ve frontmatteru
v bloku `metadata.guard` (popis v `scripts/agent_guard/README.md`). Tento
soubor je jen vstupní bod hooků; jádro je v modulech `guard_*.py`
(`guard_session.Guard` a kontroly `guard_checks_*.py`). Formát hooků
jednotlivých agentů překládají adaptéry `guard_agent_*.py`.

Stav (načtené skilly, upravené soubory, proběhlá ověření) se vede pro každou
session zvlášť v `${XDG_STATE_HOME:-~/.local/state}/agent-guard/`.

Při vnitřní chybě strážce akci nezablokuje, ale ohlásí chybu uživateli.
Pokud by chyba zablokovala všechny akce, agent by nemohl pracovat ani chybu
opravit. Testy jsou v `tests/` a spouští je `.githooks/pre-commit`.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from guard_agent_types import Decision
from guard_agents import ADAPTERS
from guard_config import load_skills
from guard_core import MAIN_AGENT
from guard_events import apply_events
from guard_rules import GuardConfigError
from guard_session import Guard
from guard_state import session_state


def run(agent: str, raw: str, root: Path, event: str = "") -> dict[str, Any]:
    """Zpracuje jednu událost hooku agenta; při vnitřní chybě akci propustí."""
    adapter = ADAPTERS[agent]
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    parsed = adapter.parse(payload, event)
    try:
        skills = load_skills(root)
        with session_state(parsed.session) as state:
            guard = Guard(root, skills, state, parsed.agent or MAIN_AGENT)
            guard.session = f"{agent}:{parsed.session}"
            decision = apply_events(guard, adapter, parsed, Path(parsed.cwd or root))
    except (GuardConfigError, re.error, yaml.YAMLError, OSError) as exc:
        decision = Decision(user_message=f"agent-guard nefunguje, akce prošla bez kontroly: {exc}")
    return adapter.render(parsed.event, decision)


def main(argv: list[str]) -> int:
    """Vstupní bod: `guard.py <agent> [událost]` čte událost hooku ze stdin."""
    agent, *event = argv[1:] or [""]
    if agent not in ADAPTERS or len(event) > 1:
        agents = "|".join(ADAPTERS)
        print(f"použití: guard.py {{{agents}}} [událost] < událost.json", file=sys.stderr)
        return 2
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
    out = run(agent, sys.stdin.read(), root, "".join(event))
    if out:
        print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
