"""Lexikální průchod řádkem shellu: operátory heredoců mimo uvozovky a komentáře."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Oddělovač heredocu: celé slovo shellu (i `EOF-X`), případně v uvozovkách.
DELIMITER = re.compile(r"""[ \t]*('[^']*'|"[^"]*"|(?:\\.|[^\s;&|<>()'"])+)""")
# Znaky, za kterými text heredocu může skončit ve spuštěném kódu: roura,
# substituce procesu `<(` / `>(`, zpětné apostrofy.
EXECUTING = ("|", "`", "<(", ">(")
SUBST = "$("
# Hodnoty Heredoc.subst mimo pozici na řádku.
NO_SUBST = -1
EARLIER_LINE = -2


@dataclass
class Heredoc:
    """Operátor heredocu na řádku.

    `subst` je pozice `$(`, ve kterém heredoc leží (NO_SUBST mimo substituci,
    EARLIER_LINE když substituce začala na dřívějším řádku).
    """

    start: int
    delimiter: str
    strip_tabs: bool
    subst: int


@dataclass
class LineScan:
    """Výsledek průchodu řádkem a kontext, který přechází na další řádek."""

    heredocs: list[Heredoc] = field(default_factory=list)
    executing: bool = False
    stack: list[tuple[str, int]] = field(default_factory=list)


def unquote(word: str) -> str:
    """Hodnota oddělovače bez uvozovek a zpětných lomítek."""
    if len(word) > 1 and word[0] == word[-1] and word[0] in "'\"":
        return word[1:-1]
    return re.sub(r"\\(.)", r"\1", word)


def _arith_end(line: str, index: int) -> int:
    """Konec aritmetiky `((…))` začínající na `index`; bez konce celý řádek."""
    depth = 0
    while index < len(line):
        if line[index] == "(":
            depth += 1
        elif line[index] == ")":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return index


def _heredoc_at(line: str, index: int, subst: int) -> tuple[Heredoc | None, int]:
    """Operátor `<<` na `index` (ne `<<<`): heredoc a pozice za ním."""
    if line.startswith("<<<", index):
        return None, index + 3
    after = index + 2
    strip_tabs = line.startswith("-", after)
    match = DELIMITER.match(line, after + strip_tabs)
    if not match:
        return None, after
    return Heredoc(index, unquote(match.group(1)), strip_tabs, subst), match.end()


def _quoted(line: str, index: int, scan: LineScan) -> int:
    """Znak v uvozovkách: posune index, otevře `$(` nebo uzavře uvozovku."""
    quote = scan.stack[-1][0]
    char = line[index]
    if quote == '"' and char == "\\":
        return index + 2
    if char == quote:
        scan.stack.pop()
    elif quote == '"' and line.startswith(SUBST, index):
        scan.stack.append((SUBST, index))
        return index + 2
    elif quote == '"' and char == "`":
        scan.executing = True
    return index + 1


def _current_subst(scan: LineScan) -> int:
    """Pozice nejvnitřnější `$(` na řádku, EARLIER_LINE z dřívějšího, jinak NO_SUBST."""
    for kind, start in reversed(scan.stack):
        if kind == SUBST:
            return start
    return NO_SUBST


def _unquoted(line: str, index: int, scan: LineScan) -> int | None:
    """Znak mimo uvozovky; None znamená komentář do konce řádku."""
    char = line[index]
    if char == "\\":
        return index + 2
    if char in "'\"":
        scan.stack.append((char, index))
    elif char == "#" and (index == 0 or line[index - 1] in " \t;&|("):
        return None
    elif line.startswith("$((", index) or line.startswith("((", index):
        return _arith_end(line, index + (char == "$"))
    elif line.startswith(SUBST, index):
        scan.stack.append((SUBST, index))
        return index + 2
    elif char == "(":
        scan.stack.append(("(", index))
    elif char == ")" and scan.stack:
        scan.stack.pop()
    elif line.startswith("<<", index):
        heredoc, after = _heredoc_at(line, index, _current_subst(scan))
        if heredoc:
            scan.heredocs.append(heredoc)
        return after
    elif any(line.startswith(token, index) for token in EXECUTING):
        scan.executing = True
    return index + 1


def scan_line(line: str, stack: list[tuple[str, int]] | None = None) -> LineScan:
    """Najde heredocy mimo uvozovky, komentáře a aritmetiku.

    `stack` je kontext neuzavřený na konci předchozího řádku (uvozovky,
    `$(`, `(`); jeho pozice jsou EARLIER_LINE, protože na tomto řádku nejsou.
    """
    scan = LineScan(stack=[(kind, EARLIER_LINE) for kind, _ in stack or []])
    index = 0
    while index < len(line):
        if scan.stack and scan.stack[-1][0] in "'\"":
            index = _quoted(line, index, scan)
            continue
        step = _unquoted(line, index, scan)
        if step is None:
            break
        index = step
    return scan
