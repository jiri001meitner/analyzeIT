#!/usr/bin/env python3
"""Společný základ `scripts/check.sh` projektů (skill `zakladani-repozitare`).

Zkontroluje změněné soubory projektu (proti `HEAD`, včetně nesledovaných),
s `--all` všechny soubory v gitu:

- shell (`*.sh` nebo shebang bash/sh): shellcheck,
- Python: konfigurace ruff na společném základu a jen schválené `noqa`
  (`guard_ruff_config`, `guard_ruff_noqa`; vždy, celý projekt), ruff check
  s pevnou verzí (`guard_tools`);
  pylint, má-li projekt `.pylintrc`,
- limit délky souborů programu (pravidlo `max_lines`, skill `modularita`)
  a žádný zdrojový JavaScript (`generated_only`, skill `typescript`),
- Markdown (`*.md`): mdl nad tělem bez YAML hlavičky (`guard_markdown`).

Strážce v `scripts/agent_guard/` má vlastní kontrolu a přeskakuje se, stejně
jako převzaté cizí soubory (`exclude` pravidla `max_lines` ze skillu `modularita`). Projektové
kontroly (testy, `check_workspace.sh`, build) přidává `scripts/check.sh` projektu.

    guard_project_check.py <kořen> [--all]

Návratový kód 1, když některá kontrola selže.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from guard_config import load_skills
from guard_git import git_output, run_tool
from guard_markdown import lint_markdown
from guard_ruff_config import ruff_gaps
from guard_rules import GuardConfigError
from guard_session import Guard
from guard_state import empty_state
from guard_tools import pinned

LINT_TIMEOUT = 900.0
SHELLS = ("bash", "sh")
SKIP_PREFIX = "scripts/agent_guard/"


def changed_files(root: Path) -> list[str]:
    """Soubory změněné proti HEAD a nesledované soubory (relativně ke kořeni)."""
    diff = git_output(root, "diff", "--name-only", "-z", "--diff-filter=ACMR", "HEAD", "--")
    untracked = git_output(root, "ls-files", "-z", "--others", "--exclude-standard", "--")
    names = (diff or "").split("\0") + (untracked or "").split("\0")
    return sorted({n for n in names if n})


def all_files(root: Path) -> list[str]:
    """Všechny soubory v gitu (relativně ke kořeni)."""
    out = git_output(root, "ls-files", "-z", "--") or ""
    return [n for n in out.split("\0") if n]


def is_shell(path: Path) -> bool:
    """Shellový skript podle přípony nebo shebangu."""
    if path.suffix == ".sh":
        return True
    if path.suffix:
        return False
    try:
        with path.open("rb") as stream:
            first = stream.readline(200).decode("utf-8", "replace")
    except OSError:
        return False
    if not first.startswith("#!"):
        return False
    words = first[2:].replace("/", " ").split()
    return any(word in SHELLS for word in words)


def run_linter(name: str, argv: list[str], root: Path) -> bool:
    """Spustí linter; výstup vypíše jen při selhání."""
    try:
        result = run_tool(argv, root, timeout=LINT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"check: {name} nejde spustit: {exc}", file=sys.stderr)
        return False
    if result.returncode != 0:
        print(result.stdout + result.stderr, file=sys.stderr)
        print(f"check: {name} selhal", file=sys.stderr)
        return False
    return True


def lint(root: Path, files: list[str]) -> bool:
    """Lintery podle typu souboru; True, když vše prošlo.

    Převzaté cizí soubory (výjimky pravidla `max_lines`) se přeskočí.
    """
    try:
        guard = Guard(root, load_skills(root), empty_state())
    except GuardConfigError as exc:
        print(f"check: pravidla strážce nejde načíst: {exc}", file=sys.stderr)
        return False
    files = [f for f in files if (root / f).is_file() and not guard.is_foreign(root / f)]
    paths = [root / f for f in files if not f.startswith(SKIP_PREFIX)]
    shells = [str(p) for p in paths if is_shell(p)]
    pythons = [str(p) for p in paths if p.suffix == ".py"]
    ok = True
    if shells:
        ok = run_linter("shellcheck", ["shellcheck", *shells], root) and ok
    for gap in ruff_gaps(root):
        print(f"check: {gap} (skill zakladani-repozitare)", file=sys.stderr)
        ok = False
    if pythons:
        try:
            ruff = str(pinned("ruff"))
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"check: ruff s pevnou verzí nejde připravit: {exc}", file=sys.stderr)
            return False
        ok = run_linter("ruff", [ruff, "check", "--no-cache", *pythons], root) and ok
        if (root / ".pylintrc").is_file():
            ok = run_linter("pylint", ["pylint", "--score=n", *pythons], root) and ok
    ok = lint_markdown(root, files) and ok
    return check_size(guard, paths) and ok


def check_size(guard: Guard, paths: list[Path]) -> bool:
    """Limit délky a druh souborů programu podle pravidel strážce projektu."""
    problems = guard.file_problems(paths)
    if problems:
        print("check: soubory proti pravidlům projektu:\n" + "\n".join(problems), file=sys.stderr)
        return False
    return True


def main(argv: list[str]) -> int:
    """Vstupní bod."""
    if not argv or argv[1:] not in ([], ["--all"]):
        print("použití: guard_project_check.py <kořen> [--all]", file=sys.stderr)
        return 2
    root = Path(argv[0]).resolve()
    files = all_files(root) if argv[1:] == ["--all"] else changed_files(root)
    scope = "vše" if argv[1:] else "změny proti HEAD"
    print(f"check: {len(files)} souborů ({scope})", file=sys.stderr)
    return 0 if lint(root, files) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
