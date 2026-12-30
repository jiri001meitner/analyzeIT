"""Příkaz, který celý běží mimo kořen projektu a na projekt se neodkazuje.

Změnu souboru v projektu, která nastala během takového příkazu, udělal někdo
jiný: souběžná session bez strážce, editor, skript uživatele. Příkaz se
přitom mohl táhnout hodiny (čekal na vstup) a bez tohoto rozlišení by se mu
přičetly všechny cizí změny z té doby.

Rozhoduje opatrně: příkaz musí začínat `cd` na absolutní cestu mimo projekt,
každé další `cd` musí vést také mimo projekt a příkaz nesmí zmínit kořen
projektu (absolutně, přes `~` ani proměnnou) ani název změněného souboru.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

CD = re.compile(r"(?:^|[;&|(]|\bthen\b|\bdo\b)\s*cd\s+(?P<dir>\"[^\"]*\"|'[^']*'|[^\s;&|)]+)")
# Konec cesty: za kořenem nesmí pokračovat název (`/srv/proj2` není `/srv/proj`).
NAME_END = r"(?![^/\s'\"`;&|)])"
PROJECT_VARS = ("$CLAUDE_PROJECT_DIR", "${CLAUDE_PROJECT_DIR}", "$PWD", "${PWD}", "$OLDPWD")


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root + os.sep)


def _targets(command: str) -> list[str] | None:
    """Cíle všech `cd`; None, když některý není absolutní (nejde ověřit)."""
    targets = []
    for match in CD.finditer(command):
        raw = os.path.expanduser(match.group("dir").strip("\"'"))
        if not os.path.isabs(raw):
            return None
        targets.append(os.path.realpath(raw))
    return targets


def runs_outside(command: str, root: Path, names: list[str]) -> bool:
    """Příkaz pracuje jen mimo projekt `root` a nezmiňuje `names`."""
    stripped = command.lstrip()
    if not stripped.startswith("cd "):
        return False
    targets = _targets(stripped)
    real = os.path.realpath(root)
    if not targets or any(_inside(t, real) for t in targets):
        return False
    home = os.path.expanduser("~")
    forms = {str(root), real}
    forms |= {"~" + f[len(home) :] for f in forms if _inside(f, home)}
    mention = re.compile("(?:" + "|".join(map(re.escape, forms)) + ")" + NAME_END)
    if mention.search(command) or any(v in command for v in PROJECT_VARS):
        return False
    return not any(n and n in command for n in names)
