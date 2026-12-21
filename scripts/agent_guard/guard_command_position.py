"""Začátek spouštěného příkazu pro pravidlo `isolate` (obal i náročný příkaz).

Vzor náročného příkazu ve skillu `izolovane-testy` začíná týmž výrazem
(`COMMAND_POSITION`), hlídá to `tests/test_repo_triggers.py`: obal se tak
pozná všude, kde se pozná i příkaz pod ním.

Výraz nesmí být kvadratický, pouští se na každý příkaz: slova a segmenty
cesty nesmí obsahovat znaky, kterými začíná další příkaz, slova prefixu
musí končit mezerou a přepínačů prefixu je nejvýš 16.
"""

from __future__ import annotations

import re
from functools import cache

# Slovo prefixu bez znaků začátku příkazu; `{}` kvůli `xargs -I{}`.
_WORD = r"(?:[^\s;&|()`{!\\'\"]|\{\})*"
COMMAND_POSITION = (
    # Oddělovač příkazů, klíčové slovo shellu, nebo prefix, který spouští další slovo.
    r"(?:^|[;&|(\n`{!]|\$\(|\b(?:then|do|else|elif)\s|(?<=\s)-exec(?:dir)?\s"
    r"|\b(?:sudo|env|nice|nohup|time|timeout|stdbuf|ionice|chrt|xargs|parallel|watch"
    r"|exec|systemd-run|(?:ba|z|da)?sh|command(?!\s+-[vV]))\s)"
    r"[\s'\"\\]*"
    # Přepínače a hodnoty prefixu (`-n 19`, `60`, `-I{}`, `sudo -u uživatel`,
    # `timeout -s KILL`), přiřazení proměnných.
    rf"(?:(?:-[ugsk]\s+[^\s;&|()`{{!\\'\"-]{_WORD}|-{_WORD}|\d+[smhd]?"
    rf"|[A-Za-z_][A-Za-z0-9_]*={_WORD})\s+['\"\\]*){{0,16}}"
    # Cesta k programu (`~/x/`, `"$ROOT"/`, `$(pwd)/`).
    r"(?:[^\s/;&|(`{!\\]*/)*"
)


@cache
def at_command_position(pattern: str) -> re.Pattern[str]:
    """Vzor `pattern` jako spouštěný příkaz (`[prefix] [cesta/]program`)."""
    return re.compile(f"{COMMAND_POSITION}(?:{pattern})")
