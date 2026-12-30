"""Sdílené skilly z linuxadm: jediný seznam pro rozvoz i kontroly.

Kanonická verze sdílených skillů je v linuxadm. `rozvoz.py` je kopíruje do
cílových projektů a kopie se v cíli nemění; kontroluje se kanonická verze.
Kontrola v cíli je proto přeskočí: styl cíle může být jiný (např. průběžné
číslování seznamů) a sdílený skill nemůže vyhovět všem stylům naráz.
Kanonický repozitář se pozná podle `rozvoz.py`, který se do cílů nekopíruje.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

# Sdílené skilly pro weby (cíle s `web = true` v projekty.toml).
WEB_SKILLS = ("web-uprava", "web-zalozeni", "web-migrace", "web-overeni")
# Sdílené skilly, které patří do každého cíle.
COMMON_SKILLS = (
    "aktualni-verze",
    "cekani-na-ci",
    "modularita",
    "povyseni-image-docker",
    "typescript",
)
SHARED_SKILLS = COMMON_SKILLS + WEB_SKILLS
CANONICAL_MARKER = "scripts/agent_guard/rozvoz.py"


def is_canonical(root: Path) -> bool:
    """Projekt je kanonickým zdrojem sdílených skillů (linuxadm)."""
    return (root / CANONICAL_MARKER).is_file()


def is_shared_copy(root: Path, rel: str) -> bool:
    """Soubor patří ke kopii sdíleného skillu v cílovém projektu."""
    parts = PurePosixPath(rel).parts
    is_shared = len(parts) > 1 and parts[0] == "skills" and parts[1] in SHARED_SKILLS
    return is_shared and not is_canonical(root)
