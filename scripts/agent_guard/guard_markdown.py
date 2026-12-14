"""Kontrola Markdownu skillů přes mdl (část `guard_project_check`).

`SKILL.md` začíná YAML hlavičkou (frontmatter), kterou mdl nezná a čte ji
jako Markdown: hlásí pak dlouhý řádek `description`, seznamy pod
`metadata.guard` a chybějící nadpis na prvním řádku. Hlavičku kontroluje
strážce (načtení pravidel, `tests/test_repo_skills.py`), mdl proto dostane
jen tělo a čísla řádků se přepočtou na celý soubor.

Kopie sdílených skillů z linuxadm se v cíli nekontrolují (`guard_shared`).

Styl je styl projektu: mdl běží v kořeni projektu a najde jeho `.mdlrc`;
projekt bez `.mdlrc`, ale se `.mdl_style.rb`, dostane styl přes `--style`.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

from guard_git import run_tool
from guard_shared import is_shared_copy

SKILL_PATTERN = "skills/*/SKILL.md"
STYLE_FILE = ".mdl_style.rb"
MDL_TIMEOUT = 300.0
DELIMITER = "---"


def is_skill(rel: str) -> bool:
    """Soubor je `SKILL.md` skillu projektu (cesta relativně ke kořeni)."""
    return PurePosixPath(rel).full_match(SKILL_PATTERN)


def split_front_matter(text: str) -> tuple[str, int]:
    """Tělo dokumentu bez YAML hlavičky a úvodních prázdných řádků.

    Vrátí tělo a počet vynechaných řádků. Bez uzavřené hlavičky se nevynechá
    nic: soubor se zkontroluje celý a mdl chybu ohlásí.
    """
    lines = text.splitlines(keepends=True)
    skip = 0
    if lines and lines[0].rstrip("\r\n") == DELIMITER:
        closing = [i for i, line in enumerate(lines[1:], 1) if line.rstrip("\r\n") == DELIMITER]
        skip = closing[0] + 1 if closing else 0
    while skip and skip < len(lines) and not lines[skip].strip():
        skip += 1
    return "".join(lines[skip:]), skip


def mdl_command(root: Path) -> list[str]:
    """Příkaz mdl se stylem projektu."""
    style = root / STYLE_FILE
    if not (root / ".mdlrc").is_file() and style.is_file():
        return ["mdl", "--style", str(style)]
    return ["mdl"]


def map_report(output: str, temp: str, rel: str, offset: int) -> list[str]:
    """Nálezy mdl pro dočasný soubor přepsané na cestu a řádky originálu."""
    pattern = re.compile(rf"^{re.escape(temp)}:(\d+): (.*)$")
    found = []
    for line in output.splitlines():
        match = pattern.match(line)
        if match:
            found.append(f"{rel}:{int(match[1]) + offset}: {match[2]}")
    return found


def lint_skill(root: Path, rel: str) -> list[str]:
    """Nálezy mdl v jednom `SKILL.md`; prázdný seznam, když je soubor čistý."""
    body, offset = split_front_matter((root / rel).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="guard-mdl-") as tmp:
        temp = Path(tmp) / "SKILL.md"
        temp.write_text(body, encoding="utf-8")
        result = run_tool([*mdl_command(root), str(temp)], root, timeout=MDL_TIMEOUT)
    if result.returncode == 0:
        return []
    found = map_report(result.stdout, str(temp), rel, offset)
    return found or [f"{rel}: mdl selhal: {(result.stdout + result.stderr).strip()}"]


def lint_skills(root: Path, rels: list[str]) -> bool:
    """mdl nad `SKILL.md` ze seznamu; True, když je vše čisté."""
    problems: list[str] = []
    for rel in sorted(r for r in rels if is_skill(r) and not is_shared_copy(root, r)):
        try:
            problems += lint_skill(root, rel)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"check: mdl nejde spustit: {exc}", file=sys.stderr)
            return False
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print("check: mdl selhal (Markdown skillů)", file=sys.stderr)
        return False
    return True
