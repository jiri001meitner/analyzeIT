"""Text heredoců, který shell nespouští (zpráva commitu, obsah souboru)."""

from __future__ import annotations

import re

from guard_heredoc_scan import EARLIER_LINE, NO_SUBST, Heredoc, LineScan, scan_line

# Znaky, za kterými začíná nový příkaz (`$(` končí na `(`).
SEGMENT_STARTS = ";&|("
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=\S*")

# Příkazy, které text heredocu jen čtou jako data. Ostatní (shelly,
# interprety, `xargs`, `ssh`, `sudo` …) ho mohou spustit, proto se jejich
# heredoc ponechá: neznámý příkaz se bere jako spouštějící.
DATA_OWNERS = frozenset({"cat", "tee", "git", "gh"})
# Příkazy, jejichž argument z `$(cat <<EOF …)` je jen text (zpráva commitu,
# tělo PR). Pro `sh -c "$(cat <<EOF)"` se text spustí.
TEXT_ARGUMENT_OWNERS = frozenset({"git", "gh"})


def owner(before: str) -> str:
    """První slovo příkazu, kterému heredoc patří (bez cesty a přiřazení proměnných)."""
    # `rfind` místo regulárního výrazu `.*[;&|(]`, který byl kvadratický.
    segment = before[max(before.rfind(c) for c in SEGMENT_STARTS) + 1 :]
    for word in segment.split():
        if not ASSIGNMENT.fullmatch(word):
            return word.rsplit("/", 1)[-1]
    return ""


def is_data(line: str, heredoc: Heredoc, scan: LineScan) -> bool:
    """Čte příkaz heredocu jeho text jen jako data?"""
    if scan.executing or owner(line[: heredoc.start]) not in DATA_OWNERS:
        return False
    if heredoc.subst == NO_SUBST:
        return True
    if heredoc.subst == EARLIER_LINE:
        return False
    return owner(line[: heredoc.subst]) in TEXT_ARGUMENT_OWNERS


def without_data_heredocs(command: str) -> str:
    """Příkaz bez těla heredoců, jejichž příkaz text jen čte jako data.

    Tělo heredocu se ponechá, kdykoli by se mohlo spustit (shell, interpret,
    roura, substituce procesu, neznámý příkaz).
    """
    lines = command.split("\n")
    kept: list[str] = []
    stack: list[tuple[str, int]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        scan = scan_line(line, stack)
        stack = scan.stack
        for heredoc in scan.heredocs:
            data = is_data(line, heredoc, scan)
            while index < len(lines):
                body = lines[index]
                index += 1
                text = body.lstrip("\t") if heredoc.strip_tabs else body
                end = text == heredoc.delimiter
                if end or not data:
                    kept.append(body)
                if end:
                    break
    return "\n".join(kept)
