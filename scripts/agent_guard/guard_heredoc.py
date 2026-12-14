"""Text heredoců, který shell nespouští (zpráva commitu, obsah souboru)."""

from __future__ import annotations

import re

HEREDOC = re.compile(r"(?<!<)<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
SEGMENT_START = re.compile(r".*(?:[;&|(]|\$\()")
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=\S*")

# Příkazy, které text heredocu spustí jako shellový skript.
RUNS_SCRIPT = frozenset(
    {
        "bash",
        "sh",
        "zsh",
        "dash",
        "ksh",
        "ssh",
        "sudo",
        "env",
        "eval",
        "exec",
        "nice",
        "timeout",
        "xargs",
        "docker",
        "podman",
        "script",
    }
)


def owner(before: str) -> str:
    """První slovo příkazu, kterému heredoc patří (bez cesty a přiřazení proměnných)."""
    segment = SEGMENT_START.sub("", before, count=1)
    for word in segment.split():
        if not ASSIGNMENT.fullmatch(word):
            return word.rsplit("/", 1)[-1]
    return ""


def without_data_heredocs(command: str) -> str:
    """Příkaz bez těla heredoců, jejichž příkaz text jen čte jako data.

    Tělo heredocu pro `bash`, `ssh` a podobné se ponechá, protože se spustí.
    """
    lines = command.split("\n")
    kept: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        for match in HEREDOC.finditer(line):
            strip_tabs, delimiter = match.group(1) == "-", match.group(3)
            runs = owner(line[: match.start()]) in RUNS_SCRIPT
            while index < len(lines):
                body = lines[index]
                index += 1
                end = (body.lstrip("\t") if strip_tabs else body) == delimiter
                if end or runs:
                    kept.append(body)
                if end:
                    break
    return "\n".join(kept)
