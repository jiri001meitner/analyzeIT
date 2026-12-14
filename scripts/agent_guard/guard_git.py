"""Git pro strážce skillů: spouštění programů, cesty a snímky `git status`.

Spouštění programů má jediné místo (`run_tool`). Stav CI je v
`guard_ci_status.py`, odchozí akce (commit, push, PR) v `guard_outgoing.py`.
Modul nezná skilly ani stav session.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

TOOL_TIMEOUT = 10
# Řádek `git status --porcelain=v1`: dva znaky stavu, mezera, cesta.
PORCELAIN_PATH = 3
CD_TARGET = re.compile(r"(?:^|[;&|(]\s*)cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|)]+)")
GIT_C_TARGET = re.compile(r"\bgit\b[^;&|\n]*?\s-C\s+(\"[^\"]+\"|'[^']+'|\S+)")


def to_abs(path: str, cwd: Path) -> Path:
    """Absolutní cesta bez rozbalování symlinků."""
    expanded = os.path.expandvars(os.path.expanduser(path.strip("'\"")))
    return Path(os.path.normpath(cwd / expanded))


def rel_to_root(path: Path, root: Path) -> str | None:
    """Cesta relativně ke kořeni projektu, nebo None mimo projekt."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return None


def file_text(path: Path) -> str:
    """Obsah textového souboru, prázdný řetězec u chyby nebo binárky."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def run_tool(
    argv: Sequence[str], cwd: Path, timeout: float = TOOL_TIMEOUT
) -> subprocess.CompletedProcess[str]:
    """Spustí program a vrátí jeho výsledek; jediné místo, kde se spouští procesy.

    Program se hledá v `PATH` a spouští se absolutní cestou, argumenty jdou
    seznamem, bez shellu. Chybějící program vyvolá `FileNotFoundError`,
    překročení času `subprocess.TimeoutExpired`; nenulový návratový kód ne.
    """
    program = shutil.which(argv[0])
    if program is None:
        raise FileNotFoundError(f"program {argv[0]} není v PATH")
    return subprocess.run(  # noqa: S603 - absolutní cesta, seznam argumentů, bez shellu
        [program, *argv[1:]],
        cwd=cwd,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        check=False,
    )


def git_output(directory: Path, *args: str) -> str | None:
    """Výstup příkazu git v adresáři, nebo None, když git selže nebo chybí."""
    try:
        result = run_tool(["git", *args], directory)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def snapshot(root: Path) -> dict[str, list[int]]:
    """Změněné a nesledované soubory projektu s mtime a velikostí.

    Klíčem je cesta relativně ke kořeni projektu. Ten může být podadresářem
    repozitáře (podprojekt s vlastním `skills/`), kdežto `git status
    --porcelain` vypisuje cesty vždy od kořene repozitáře, proto se převádějí.
    """
    top = git_output(root, "rev-parse", "--show-toplevel")
    out = git_output(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", ".")
    if top is None or out is None:
        return {}
    prefix = rel_to_root(Path(os.path.realpath(root)), Path(os.path.realpath(top.strip())))
    prefix = "" if prefix in (None, ".") else prefix + "/"
    result: dict[str, list[int]] = {}
    entries = out.split("\0")
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) <= PORCELAIN_PATH:
            continue
        if entry[0] in "RC":
            index += 1  # původní název u přejmenování
        rel = entry[PORCELAIN_PATH:]
        if not rel.startswith(prefix):
            continue
        rel = rel[len(prefix) :]
        with contextlib.suppress(OSError):
            stat = (root / rel).stat()
            result[rel] = [stat.st_mtime_ns, stat.st_size]
            continue
        result[rel] = [0, -1]
    return result


def changed_files(before: dict[str, list[int]], after: dict[str, list[int]]) -> list[str]:
    """Soubory, které se mezi dvěma snímky změnily."""
    keys = set(before) | set(after)
    return sorted(k for k in keys if before.get(k) != after.get(k))


def effective_dirs(command: str, cwd: Path) -> list[Path]:
    """Adresáře, ve kterých příkaz pracuje (`cd`, `git -C`, jinak cwd)."""
    dirs = [to_abs(m, cwd) for m in CD_TARGET.findall(command)]
    dirs += [to_abs(m, cwd) for m in GIT_C_TARGET.findall(command)]
    return dirs or [cwd]
