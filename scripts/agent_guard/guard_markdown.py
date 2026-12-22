#!/usr/bin/env python3
"""Kontrola Markdownu přes mdl: každý soubor `.md` projektu, bez výjimek.

Volá ji `scripts/check.sh` projektů (`guard_project_check`) pro změněné
soubory a `.githooks/pre-commit` pro všechny soubory Markdownu v indexu:

    guard_markdown.py <kořen> <soubor>…   # soubory relativně ke kořeni
    guard_markdown.py <kořen> --all       # všechny soubory .md v gitu

YAML hlavičku (frontmatter: `SKILL.md`, stránky Jekyllu) mdl nezná a čte ji
jako Markdown. Hlavičku kontroluje strážce nebo generátor webu, mdl proto
dostane jen tělo a čísla řádků se přepočtou na celý soubor. Hlavička
s `title:` (stránka webu, titulek vykreslí šablona jako H1) platí jako nadpis
první úrovně (jako `front_matter_title` v markdownlint): tělo bez vlastního
H1 dostane před sebou zástupný nadpis. Má-li tělo H1 (dokument pro PDF, kde
`title:` jsou jen metadata), kontroluje se beze změny. Vkládá-li
šablona před obsah další nadpisy (lokalita pod H2 šablony), popisuje je
soubor `.mdl_sablona` v adresáři obsahu nebo nad ním: řádky s `#` jsou
nadpisy šablony (místo zástupného titulku), ostatní řádky komentář.

Nekontrolují se převzaté cizí soubory (`exclude` pravidla `max_lines`, např.
`collections/`, `vendor/`) a kopie sdílených skillů z linuxadm (kontrolují
se tam). Styl: `.mdlrc` projektu, jinak `.mdl_style.rb` projektu, jinak
společný styl strážce `mdl_styl.rb` (všechna pravidla mdl). Chybí-li mdl,
kontrola selže.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from guard_git import run_tool
from guard_max_lines import load_guard, tracked_files
from guard_shared import is_shared_copy

STYLE_FILE = ".mdl_style.rb"
SHARED_STYLE = Path(__file__).resolve().with_name("mdl_styl.rb")
MDL_TIMEOUT = 600.0
DELIMITER = "---"
SUFFIXES = (".md", ".markdown")
TITLE = re.compile(r"^title\s*:")
H1 = re.compile(r"^# ", re.MULTILINE)
FENCED = re.compile(r"^ {0,3}(```|~~~).*?^ {0,3}\1", re.MULTILINE | re.DOTALL)
TEMPLATE_FILE = ".mdl_sablona"
# Zástupný nadpis za titulek z hlavičky a prázdný řádek za ním.
TITLE_HEADING = "# Titulek z hlavičky\n\n"


def is_markdown(rel: str) -> bool:
    """Soubor je Markdown podle přípony."""
    return rel.lower().endswith(SUFFIXES)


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


def template_headings(root: Path, rel: str) -> str:
    """Nadpisy šablony z nejbližšího `.mdl_sablona` nad souborem ("" = žádný)."""
    folder = (root / rel).parent
    while folder == root or root in folder.parents:
        spec = folder / TEMPLATE_FILE
        if spec.is_file():
            lines = spec.read_text(encoding="utf-8").splitlines()
            return "".join(f"{line}\n\n" for line in lines if line.startswith("#"))
        folder = folder.parent
    return ""


def with_title(text: str, template: str = "") -> tuple[str, tuple[int, int, int]]:
    """Tělo pro mdl a (vynechané řádky, vložené řádky, řádek titulku nebo 0).

    Nadpisy šablony se vloží vždy, zástupný titulek jen s `title:` v hlavičce
    a bez vlastního H1 v těle.
    """
    body, skip = split_front_matter(text)
    header = text.splitlines()[:skip]
    title = next((i + 1 for i, line in enumerate(header) if TITLE.match(line)), 0)
    prefix = template or (TITLE_HEADING if title and not H1.search(FENCED.sub("", body)) else "")
    return prefix + body, (skip, prefix.count("\n"), title)


def mdl_command(root: Path) -> list[str]:
    """Příkaz mdl se stylem projektu, jinak se společným stylem strážce."""
    if (root / ".mdlrc").is_file():
        return ["mdl"]
    style = root / STYLE_FILE
    return ["mdl", "--style", str(style if style.is_file() else SHARED_STYLE)]


def map_report(output: str, temp: Path, offsets: dict[str, tuple[int, int, int]]) -> list[str]:
    """Nálezy mdl pro dočasné kopie přepsané na cesty a řádky originálů.

    Nález na vloženém nadpisu se hlásí na řádku titulku, bez titulku na
    prvním řádku souboru.
    """
    pattern = re.compile(rf"^{re.escape(str(temp))}/(.+?):(\d+): (.*)$")
    found = []
    for line in output.splitlines():
        match = pattern.match(line)
        if match and match[1] in offsets:
            skip, added, title = offsets[match[1]]
            line_no = int(match[2])
            number = line_no - added + skip if line_no > added else title or 1
            found.append(f"{match[1]}:{number}: {match[3]}")
    return found


def lint_files(root: Path, rels: list[str]) -> list[str]:
    """Nálezy mdl v zadaných souborech (jeden běh mdl nad kopiemi těl)."""
    if not rels:
        return []
    offsets: dict[str, tuple[int, int, int]] = {}
    with tempfile.TemporaryDirectory(prefix="guard-mdl-") as tmp:
        temp = Path(tmp)
        for rel in rels:
            text = (root / rel).read_text(encoding="utf-8")
            body, offsets[rel] = with_title(text, template_headings(root, rel))
            copy = temp / rel
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(body, encoding="utf-8")
        result = run_tool([*mdl_command(root), str(temp)], root, timeout=MDL_TIMEOUT)
        if result.returncode == 0:
            return []
        found = map_report(result.stdout, temp, offsets)
    return found or [f"mdl selhal: {(result.stdout + result.stderr).strip()}"]


def markdown_files(root: Path, rels: list[str]) -> list[str]:
    """Soubory Markdownu projektu ze seznamu (bez kopií sdílených skillů)."""
    return sorted(
        r for r in rels if is_markdown(r) and (root / r).is_file() and not is_shared_copy(root, r)
    )


def lint_markdown(root: Path, rels: list[str]) -> bool:
    """mdl nad soubory Markdownu ze seznamu; True, když je vše čisté."""
    try:
        problems = lint_files(root, markdown_files(root, rels))
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"check: mdl nejde spustit: {exc}", file=sys.stderr)
        return False
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print("check: mdl selhal (Markdown)", file=sys.stderr)
        return False
    return True


def main(argv: list[str]) -> int:
    """Vstupní bod (pre-commit, přehled dluhu s `--all`)."""
    if not argv:
        print("použití: guard_markdown.py <kořen> (<soubor>… | --all)", file=sys.stderr)
        return 2
    root = Path(argv[0]).resolve()
    guard = load_guard(root, "markdown")
    if guard is None:
        return 1
    files = tracked_files(root) if argv[1:] == ["--all"] else argv[1:]
    files = [f for f in files if not guard.is_foreign(root / f)]
    return 0 if lint_markdown(root, files) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
