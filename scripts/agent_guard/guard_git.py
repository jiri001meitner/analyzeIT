"""Git pro strážce skillů: spouštění programů, cesty a snímky `git status`.

Programy spouští `run_tool` (seznam argumentů, bez shellu). Stav CI je v
`guard_ci_status.py`, odchozí akce (commit, push, PR) v `guard_outgoing.py`.
Modul nezná skilly ani stav session.
"""

from __future__ import annotations

import os
import re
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
    argv: Sequence[str], cwd: Path, timeout: float = TOOL_TIMEOUT, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Spustí program seznamem argumentů bez shellu; program se hledá v `PATH`.

    Výstup se zachytí jako text. Chybějící program vyvolá `FileNotFoundError`,
    překročení času `subprocess.TimeoutExpired`; nenulový návratový kód ne.
    """
    return subprocess.run(
        list(argv),
        cwd=cwd,
        input=stdin,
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


SNAPSHOT_FIELDS = 3  # mtime, velikost, otisk obsahu; starší stav sessions má jen dvě


def content_hashes(root: Path, rels: list[str]) -> dict[str, str]:
    """Otisky obsahu existujících souborů (`git hash-object`, jedno volání gitu)."""
    present = [rel for rel in rels if (root / rel).is_file()]
    if not present:
        return {}
    try:
        result = run_tool(
            ["git", "hash-object", "--no-filters", "--stdin-paths"],
            root,
            stdin="\n".join(present) + "\n",
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    hashes = result.stdout.split()
    if result.returncode != 0 or len(hashes) != len(present):
        return {}
    return dict(zip(present, hashes, strict=True))


def snapshot(root: Path) -> dict[str, list[int | str]]:
    """Změněné a nesledované soubory projektu: mtime, velikost a otisk obsahu.

    Klíčem je cesta relativně ke kořeni projektu. Ten může být podadresářem
    repozitáře (podprojekt s vlastním `skills/`), kdežto `git status
    --porcelain` vypisuje cesty vždy od kořene repozitáře, proto se převádějí.
    O změně rozhoduje otisk obsahu; mtime slouží jen k určení, kdy se soubor
    změnil (deník souběžných sessions).
    """
    top = git_output(root, "rev-parse", "--show-toplevel")
    out = git_output(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", ".")
    if top is None or out is None:
        return {}
    prefix = rel_to_root(Path(os.path.realpath(root)), Path(os.path.realpath(top.strip())))
    prefix = "" if prefix in (None, ".") else prefix + "/"
    stats: dict[str, list[int]] = {}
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
        try:
            stat = (root / rel).stat()
            stats[rel] = [stat.st_mtime_ns, stat.st_size]
        except OSError:
            stats[rel] = [0, -1]
    hashes = content_hashes(root, list(stats))
    return {rel: [*stat, hashes.get(rel, "")] for rel, stat in stats.items()}


def changed_files(
    before: dict[str, list[int | str]], after: dict[str, list[int | str]], root: Path
) -> list[str]:
    """Soubory, jejichž obsah se mezi dvěma snímky změnil (podle otisku obsahu).

    Soubor, který ze snímku jen zmizel (commit, `git add`), se porovná podle
    otisku současného obsahu: commit ověřeného souboru není úprava. Soubor,
    který se ve snímku nově objevil, byl předtím čistý a jeho dřívější obsah
    snímek nezná, proto se bere jako změněný. Bez otisku (smazaný soubor,
    selhání gitu) rozhoduje opatrně: změna.
    """
    gone = [k for k in before if k not in after]
    now = content_hashes(root, gone)

    def differs(rel: str) -> bool:
        old = before.get(rel)
        new = after.get(rel)
        if old is None or new is None:
            current = now.get(rel, "")
            return old is None or not current or len(old) < SNAPSHOT_FIELDS or old[2] != current
        if len(old) < SNAPSHOT_FIELDS or len(new) < SNAPSHOT_FIELDS or not old[2] or not new[2]:
            return old != new
        return old[2] != new[2]

    return sorted(k for k in set(before) | set(after) if differs(k))


def effective_dirs(command: str, cwd: Path) -> list[Path]:
    """Adresáře, ve kterých příkaz pracuje (`cd`, `git -C`, jinak cwd)."""
    dirs = [to_abs(m, cwd) for m in CD_TARGET.findall(command)]
    dirs += [to_abs(m, cwd) for m in GIT_C_TARGET.findall(command)]
    return dirs or [cwd]
