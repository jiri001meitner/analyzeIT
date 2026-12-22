"""Přiřazení změn souborů session, která je skutečně udělala (`guard_activity`)."""

from __future__ import annotations

import time
from pathlib import Path

import guard_activity
from guard_core import GuardBase


class ActivityChecks(GuardBase):
    """Zápis oken akcí do sdíleného deníku a odfiltrování cizích změn."""

    def activity_begin(self, ident: str, path: Path | None = None, command: str = "") -> None:
        """Začátek příkazu (ident = id volání, text) nebo úpravy nástrojem (path)."""
        if self.actor:
            guard_activity.begin(self.actor, self.root, ident, path, command)

    def activity_end(self, ident: str) -> int:
        """Konec akce; vrátí její začátek (bez záznamu: teď)."""
        start = guard_activity.end(self.actor, ident) if self.actor else None
        return start if start is not None else time.time_ns()

    def own_changes(
        self, changed: list[str], after: dict[str, list[int | str]], since: int
    ) -> tuple[list[str], str]:
        """Změněné soubory bez těch, které podle deníku udělala jiná session.

        Vrátí i zprávu o cizích změnách; ověření za ně patří jejich autorovi.
        """
        if not self.actor or not changed:
            return changed, ""
        mtimes = {self.root / rel: max(int(after.get(rel, [0])[0]), 0) for rel in changed}
        foreign = guard_activity.foreign_changes(self.actor, self.root, mtimes, since)
        note = ""
        if foreign:
            others = ", ".join(sorted(set(foreign.values())))
            names = ", ".join(sorted(p.relative_to(self.root).as_posix() for p in foreign))
            note = f"Změny {names} udělala souběžně jiná session ({others}), nepřičítají se ti."
        return [rel for rel in changed if self.root / rel not in foreign], note
