"""Sdílený deník aktivity sessions: kdo v kterém stromu kdy pracoval.

Snímek `git status` před příkazem a po něm nepozná, kdo soubor změnil. Když
ve stejném stromu souběžně pracuje jiný agent, jeho změny by se přičetly
cizímu příkazu. Každá session proto zapisuje do společného deníku okna svých
akcí (příkaz; úprava nástrojem i s cestou) a změněný soubor se přičte:

1. session, jejíž úprava nástrojem si cestu nárokovala a jejíž okno
   obsahuje čas změny: přesné přiřazení;
2. jinak příkazu, jehož okno čas změny obsahuje, s přednostní příkazů,
   které soubor zmiňují (cestou nebo názvem), a pak nejužšího okna:
   krátký příkaz uvnitř dlouhého (rozvoz, testy) změnu udělal spíš;
3. jinak té, která změnu zjistila (např. úprava v editoru uživatele).

Čas změny je mtime souboru, nejdřív však začátek akce, která změnu
zjistila (změna nastala až po jejím snímku); u smazaného souboru právě ten.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from guard_state import state_dir

JOURNAL = "activity.json"
KEEP_NS = 2 * 3600 * 10**9
# Okno bez konce (agent konec nepředal nebo akce ještě běží) se bere nejvýš takhle dlouhé.
OPEN_MAX_NS = 30 * 60 * 10**9
# Rezerva na hrubé hodiny jádra u mtime (tik ~4 ms).
SLACK_NS = 20 * 10**6

COMMAND_MAX = 4000

Entry = dict[str, Any]


@contextlib.contextmanager
def journal() -> Iterator[list[Entry]]:
    """Deník pod zámkem; staré záznamy se při uložení zahodí."""
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / JOURNAL
    with open(directory / f"{JOURNAL}.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries: list[Entry] = []
        with contextlib.suppress(json.JSONDecodeError, OSError):
            loaded = json.loads(path.read_text(encoding="utf-8"))
            entries = [e for e in loaded if isinstance(e, dict)]
        yield entries
        limit = time.time_ns() - KEEP_NS
        entries[:] = [e for e in entries if int(e.get("end") or e["start"]) >= limit]
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries), encoding="utf-8")
        tmp.replace(path)


def begin(actor: str, root: Path, ident: str, path: Path | None = None, command: str = "") -> None:
    """Začátek akce: příkaz (ident = id volání, text) nebo úprava nástrojem (s cestou)."""
    entry = {
        "actor": actor,
        "root": os.path.realpath(root),
        "id": ident,
        "start": time.time_ns(),
        "end": None,
        "path": os.path.realpath(path) if path else "",
        "command": command[:COMMAND_MAX],
    }
    with journal() as entries:
        entries.append(entry)


def end(actor: str, ident: str) -> int | None:
    """Konec akce; vrátí její začátek (None = akce v deníku není)."""
    with journal() as entries:
        for entry in reversed(entries):
            if entry["actor"] == actor and entry["id"] == ident and entry["end"] is None:
                entry["end"] = time.time_ns()
                return int(entry["start"])
    return None


def _window(entry: Entry, now: int) -> tuple[int, int]:
    start = int(entry["start"])
    stop = entry["end"] if entry["end"] is not None else min(now, start + OPEN_MAX_NS)
    return start - SLACK_NS, int(stop) + SLACK_NS


def owner(entries: list[Entry], root: str, path: Path, mtime: int, since: int) -> str:
    """Session, které změna souboru patří; prázdné = nikomu z deníku.

    `since` je začátek akce, která změnu zjistila.
    """
    now = time.time_ns()
    real = os.path.realpath(path)
    names = {path.name, os.path.relpath(real, root)}
    changed_at = max(mtime, since)
    candidates = []
    for entry in entries:
        low, high = _window(entry, now)
        if entry["root"] != root or not low <= changed_at <= high:
            continue
        if entry["path"] == real:
            return str(entry["actor"])
        if not entry["path"]:
            silent = not any(n in str(entry.get("command", "")) for n in names)
            candidates.append((silent, high - low, str(entry["actor"])))
    return min(candidates)[2] if candidates else ""


def foreign_changes(
    actor: str, root: Path, changed: dict[Path, int], since: int
) -> dict[Path, str]:
    """Změněné soubory (cesta → mtime, 0 = smazán), které patří jiné session."""
    real_root = os.path.realpath(root)
    with journal() as entries:
        owners = {p: owner(entries, real_root, p, m, since) for p, m in changed.items()}
    return {p: o for p, o in owners.items() if o and o != actor}
