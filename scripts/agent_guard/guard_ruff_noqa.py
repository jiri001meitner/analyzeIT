"""Výjimky z ruff (`noqa`) jen podle evidence, kterou mění uživatel.

Každý komentář `# noqa: <KÓD>` ve vlastním kódu projektu musí odpovídat řádku
evidence `ruff-vyjimky.txt` v kořeni projektu: `<glob cesty> <KÓD>[,<KÓD>…]`
a za `#` důvod. Evidenci upravuje jen uživatel osobně; úpravu agentem strážce
zamítne (`guard_checks_size.py`). Holé `# noqa` a výjimka pro celý soubor
(`# ruff: noqa`) jsou zakázané vždy. Vestavěné výjimky nejsou.
Komentáře se hledají tokenizérem Pythonu, text v řetězcích se nepočítá.
"""

from __future__ import annotations

import io
import re
import sys
import tokenize
from pathlib import Path, PurePosixPath

from guard_git import file_text, git_output

EXCEPTIONS = "ruff-vyjimky.txt"
FOREIGN = ("collections/ansible_collections/",)
NOQA = re.compile(r"#\s*noqa\b:?\s*(?P<codes>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*)?", re.IGNORECASE)
FILE_NOQA = re.compile(r"#\s*(?:ruff|flake8)\s*:\s*noqa", re.IGNORECASE)
FIELDS = 2


def approved(root: Path) -> list[tuple[str, frozenset[str]]]:
    """Schválené výjimky: řádky evidence `<glob> <kódy> # důvod`."""
    found: list[tuple[str, frozenset[str]]] = []
    for line in file_text(root / EXCEPTIONS).splitlines():
        parts = line.split("#", 1)[0].split()
        if len(parts) == FIELDS:
            found.append((parts[0], frozenset(c.strip() for c in parts[1].split(","))))
    return found


def comments(text: str) -> list[tuple[int, str]]:
    """Komentáře souboru s čísly řádků (bez textu v řetězcích)."""
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return [(tok.start[0], tok.string) for tok in tokens if tok.type == tokenize.COMMENT]


def file_gaps(rel: str, text: str, allowed: list[tuple[str, frozenset[str]]]) -> list[str]:
    """Neschválené výjimky v jednom souboru."""
    try:
        found = comments(text)
    except (tokenize.TokenError, SyntaxError) as exc:
        return [f"{rel}: nejde projít komentáře ({exc})"]
    codes_here = set().union(*(c for g, c in allowed if PurePosixPath(rel).full_match(g)))
    gaps = []
    for line, comment in found:
        if FILE_NOQA.search(comment):
            gaps.append(f"{rel}:{line}: výjimka pro celý soubor (`ruff: noqa`) je zakázaná")
            continue
        match = NOQA.search(comment)
        if match is None:
            continue
        codes = re.split(r"\s*,\s*", match["codes"].upper()) if match["codes"] else []
        if not codes:
            gaps.append(f"{rel}:{line}: holé `noqa` bez kódu pravidla je zakázané")
        gaps += [
            f"{rel}:{line}: `noqa: {code}` chybí v {EXCEPTIONS} (schvaluje jen uživatel)"
            for code in codes
            if code not in codes_here
        ]
    return gaps


def noqa_gaps(root: Path) -> list[str]:
    """Neschválené výjimky `noqa` ve všech Python souborech projektu."""
    listed = git_output(root, "ls-files", "--cached", "--others", "--exclude-standard", "*.py")
    allowed = approved(root)
    gaps = []
    for rel in sorted(set((listed or "").splitlines())):
        if rel.startswith(FOREIGN):
            continue
        text = file_text(root / rel)
        if "noqa" in text:
            gaps += file_gaps(rel, text, allowed)
    return gaps


def main(argv: list[str]) -> int:
    """Kontrola souborů strážce (`check.sh`): cesty relativně k adresáři strážce."""
    gaps = []
    for name in argv:
        rel = "scripts/agent_guard/" + name.removeprefix("./")
        gaps += file_gaps(rel, file_text(Path(name)), [])
    for gap in gaps:
        print(f"check: {gap}", file=sys.stderr)
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
