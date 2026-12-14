"""Cesty pro strážce: povinné soubory skillů, symlinky skillů a shoda s globy."""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

from guard_git import file_text, rel_to_root
from guard_rules import PathRule

SKILL_DIR = re.compile(r"^skills/([^/]+)/")


def required_path(raw: str, root: Path) -> str:
    """Skutečná cesta souboru z `requires` (relativně ke kořeni, `~/` nebo absolutní)."""
    expanded = os.path.expanduser(raw)
    base = Path(expanded) if os.path.isabs(expanded) else root / expanded
    return os.path.realpath(base)


def real_rel(path: Path, root: Path) -> str | None:
    """Cesta po rozbalení symlinků relativně ke skutečnému kořeni projektu.

    Skilly jsou dostupné i přes symlinky `.claude/skills` a `.agents/skills`,
    takže stejný soubor má víc cest; porovnává se až skutečná cesta.
    """
    return rel_to_root(Path(os.path.realpath(path)), Path(os.path.realpath(root)))


def skill_md_name(path: Path, root: Path) -> str | None:
    """Název skillu, pokud cesta (i přes symlink) vede na jeho SKILL.md."""
    rel = real_rel(path, root) or ""
    match = SKILL_DIR.match(rel)
    if match and rel == f"skills/{match.group(1)}/SKILL.md":
        return match.group(1)
    return None


def glob_matches(rule: PathRule, path: Path, root: Path) -> bool:
    """Shoda absolutní cesty s globem pravidla."""
    if rule.glob.startswith(("/", "~")):
        pattern = os.path.expanduser(rule.glob)
        return PurePosixPath(path.as_posix()).full_match(pattern)
    rel = rel_to_root(path, root)
    return rel is not None and PurePosixPath(rel).full_match(rule.glob)


def path_rule_matches(rule: PathRule, path: Path, root: Path, extra_text: str = "") -> bool:
    """Shoda cesty a případně obsahu (současný obsah + nový text úpravy)."""
    if not glob_matches(rule, path, root):
        return False
    if rule.contains is None:
        return True
    return bool(rule.contains.search(file_text(path)) or rule.contains.search(extra_text))
