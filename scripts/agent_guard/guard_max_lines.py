#!/usr/bin/env python3
"""Kontrola souborů programu: limit délky (pravidlo `max_lines`, skill `modularita`)
a soubory, které smí vzniknout jen sestavením (`generated_only`, skill `typescript`).

Stejná pravidla jako strážce při úpravách, ale pro zadané soubory nebo pro
celý repozitář. Volá ji `.githooks/pre-commit` pro soubory v commitu, takže
limit platí i pro změny mimo agenta.

    guard_max_lines.py <kořen> <soubor>…   # soubory relativně ke kořeni
    guard_max_lines.py <kořen> --all       # všechny soubory v gitu (přehled dluhu)

Návratový kód 1, když některý soubor pravidlo porušuje.
"""

from __future__ import annotations

import sys
from pathlib import Path

from guard_config import load_skills
from guard_git import git_output
from guard_rules import GuardConfigError
from guard_session import Guard
from guard_state import empty_state


def tracked_files(root: Path) -> list[str]:
    """Soubory projektu v gitu (relativně ke kořeni)."""
    out = git_output(root, "ls-files", "-z", "--", ".") or ""
    return [f for f in out.split("\0") if f]


def load_guard(root: Path, label: str) -> Guard | None:
    """Pravidla strážce projektu; None (a hlášení), když je nejde načíst."""
    try:
        return Guard(root, load_skills(root), empty_state())
    except GuardConfigError as exc:
        print(f"{label}: pravidla strážce nejde načíst: {exc}", file=sys.stderr)
        return None


def main(argv: list[str]) -> int:
    """Vstupní bod."""
    if not argv:
        print("použití: guard_max_lines.py <kořen> (<soubor>… | --all)", file=sys.stderr)
        return 2
    root = Path(argv[0]).resolve()
    guard = load_guard(root, "max_lines")
    if guard is None:
        return 1
    files = tracked_files(root) if argv[1:] == ["--all"] else argv[1:]
    paths = [root / f for f in files if (root / f).is_file()]
    problems = guard.file_problems(paths)
    if problems:
        print("Soubory proti pravidlům projektu:\n" + "\n".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
