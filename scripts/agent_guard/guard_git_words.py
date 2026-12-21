"""Podpříkaz gitu v příkazu shellu (`git -C x push`), rozebraný po slovech.

Průchod bez rekurze a bez zpětného vracení: regulární výraz se vnořenými
`$(…)` a přepínači se u delšího vstupu vracel sekundy na příkaz. Každé
volání gitu se rozebírá zvlášť (nejde poznat, zda leží v uvozovkách), proto
je jejich počet omezený: nad `MAX_CALLS` se podpříkaz bere jako nejistý.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

# Slovo `git` (i `/usr/bin/git`, `\git`, `"git"`, `'git'`, `'git push'`,
# ne `.git` ani `git-lfs`); za ním mezera.
GIT_WORD = re.compile(r"""(?<![^\s;&|()`/\\'"])(?:git|"git"|'git')(?=[ \t]|\\\n)""")
# Konec jednoduchého příkazu: další příkaz, roura, podshell. Zpětný apostrof
# končí příkaz jen tehdy, když volání gitu leží v jeho substituci.
END = frozenset(";&|\n()")
BLANK = frozenset(" \t")
# Nejvíc rozebraných volání gitu v jednom příkazu; rozbor každého je lineární.
MAX_CALLS = 32
# Nejvíc slov za `git` před podpříkazem (globální přepínače a jejich hodnoty).
MAX_OPTIONS = 24
# Přesměrování (`2>/dev/null`, `>`, `2>&1`); samotný operátor bere další slovo.
REDIRECT = re.compile(r"\d*(?:[<>]|&>)")
REDIRECT_ALONE = re.compile(r"\d*(?:[<>]+|&>+)&?")
# Globální přepínače gitu, které berou hodnotu v dalším slově.
WITH_VALUE = frozenset(
    {
        "-C",
        "-c",
        "--git-dir",
        "--work-tree",
        "--namespace",
        "--super-prefix",
        "--config-env",
        "--attr-source",
    }
)


def skip_group(text: str, i: int) -> int:
    """Pozice za `"…"` nebo `$(…)` začínajícím na `i`, s libovolným vnořením.

    Zásobník místo rekurze: hluboké vnoření nesmí shodit strážce.
    """
    if text.startswith("$(", i):
        stack, j = [")"], i + 2
    else:
        stack, j = ['"'], i + 1
    while j < len(text) and stack:
        char = text[j]
        if char == "\\":
            j += 2
            continue
        if stack[-1] == '"':
            if char == '"':
                stack.pop()
            elif text.startswith("$(", j):
                stack.append(")")
                j += 1
        elif char == "'":
            end = text.find("'", j + 1)
            j = len(text) - 1 if end < 0 else end
        elif char == '"':
            stack.append('"')
        elif char == "(":
            stack.append(")")
        elif char == ")":
            stack.pop()
        j += 1
    return min(j, len(text))


def _ends_word(text: str, i: int, word: list[str]) -> bool:
    """Končí na pozici `i` slovo (mezera, `\\`+nový řádek, konec příkazu)?"""
    char = text[i]
    if char == "&" and word and word[-1] in "<>":
        return False  # `2>&1`
    return text.startswith("\\\n", i) or char in BLANK or char in END


def words(text: str, i: int, in_backtick: bool = False) -> Iterator[str]:
    """Slova jednoduchého příkazu od `i` bez uvozovek.

    `in_backtick`: příkaz leží v substituci `` `…` ``, která ho ukončí.
    Jinak je `` `…` `` součást slova (`git -C `pwd` push`).
    """
    word: list[str] = []
    started = False
    while i < len(text):
        char = text[i]
        backtick_end = char == "`" and (in_backtick or text.find("`", i + 1) < 0)
        if backtick_end or _ends_word(text, i, word):
            if started:
                yield "".join(word)
                word, started = [], False
            if char in END or backtick_end:
                return
            i += 2 if char == "\\" else 1
            continue
        if char == "#" and not started:
            return
        started = True
        if char == "'":
            end = text.find("'", i + 1)
            end = len(text) if end < 0 else end
            word.append(text[i + 1 : end])
            i = end + 1
        elif char == '"' or text.startswith("$(", i):
            end = skip_group(text, i)
            word.append(text[i + 1 : end - 1] if char == '"' else text[i:end])
            i = end
        elif char == "\\":
            word.append(text[i + 1 : i + 2])
            i += 2
        elif char == "`":
            end = text.find("`", i + 1)
            word.append(text[i : end + 1])
            i = end + 1
        else:
            word.append(char)
            i += 1
    if started:
        yield "".join(word)


def subcommand(text: str, i: int, in_backtick: bool = False) -> str | None:
    """Podpříkaz gitu za globálními přepínači (slova začínají na `i`).

    None, když přepínačů je víc než `MAX_OPTIONS`: rozbor se nevyplatí
    a podpříkaz je nejistý.
    """
    take_value = False
    for count, word in enumerate(words(text, i, in_backtick)):
        if count >= MAX_OPTIONS:
            return None
        if take_value:
            take_value = False
        elif word in WITH_VALUE or REDIRECT_ALONE.fullmatch(word):
            take_value = True
        # Přepínač, přesměrování, nebo rozvinutí proměnné (`git $GITOPTS push`).
        elif not word.startswith(("-", "$")) and not REDIRECT.match(word):
            return word
    return ""


def git_subcommands(command: str) -> Iterator[str | None]:
    """Podpříkazy volání gitu v příkazu; None, když je volání příliš mnoho."""
    for count, match in enumerate(GIT_WORD.finditer(command)):
        if count >= MAX_CALLS:
            yield None
            return
        before = command[: match.start()]
        # Lichý počet neescapovaných `` ` `` před voláním: leží v substituci.
        in_backtick = (before.count("`") - before.count("\\`")) % 2 == 1
        yield subcommand(command, match.end(), in_backtick)


def runs_git(command: str, *names: str) -> bool:
    """Volá příkaz některý z podpříkazů gitu `names`? Při nejistotě ano."""
    return any(found is None or found in names for found in git_subcommands(command))
