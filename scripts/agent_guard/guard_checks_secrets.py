"""Tajemství natvrdo v souborech: agent je nevypíše a nedostanou se do gitu.

Výstup nástroje je součástí kontextu modelu, vypsané heslo je tedy prozrazené.
Čtení souboru s tajemstvím (nástroj Read, `cat`, `head`, `grep`…) se proto
zamítne předem a soubor s tajemstvím, který git neignoruje, neprojde úpravou,
koncem práce ani pre-commitem. Hlášení nese jen řádky a názvy, nikdy hodnotu.
Pojistka chrání před nehodou, ne před úmyslným obejitím: nevidí čtení
interpretem, přes ssh, z historie gitu ani rekurzivní `grep` adresáře.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from guard_agent_types import Decision
from guard_git import effective_dirs, to_abs
from guard_heredoc import without_data_heredocs
from guard_secrets import file_secrets

FILTER = "bezpecny_log.sh"
MAX_FILES = 200
# Kolik nálezů v souboru se vypíše.
SHOWN = 5
# Vymyšlené hodnoty: testy, vzory konfigurace a prostředí CI; otisky překladů.
SAMPLE = re.compile(
    r"(?:^|/)(?:tests?|testdata|fixtures|l10n)/|_test\.|(?:^|/)test[-_]|\.test\.|-e2e\."
    r"|\.example\b|\.env\.ci$"
)
PRINTS = re.compile(
    r"^(?:(?:do|then|else|sudo|command|time|timeout\s+\S+|[({!])\s*)*(?:\w+=\S*\s+)*(?:\S*/)?"
    r"(?:cat|bat|head|tail|less|more|nl|tac|sed|awk|grep|rg|cut|sort|uniq|diff|strings"
    r"|xxd|od|base64|jq|column|tr|paste)\s"
)
# Výstup nejde do kontextu: uloží se do souboru, nebo z něj zbude počet, otisk či název.
SILENT = re.compile(
    r"(?<![0-9&>])>{1,2}\s*(?!&|/dev/(?:std|tty))\S"
    r"|^\s*(?:wc|sha\d+sum|md5sum|cmp)\b|^\s*(?:grep|rg)\s(?:.*\s)?-[A-Za-z]*[clqL]"
    r"|^\s*sed\s(?:.*\s)?-[A-Za-z]*i"
)


def printing_stages(command: str) -> list[str]:
    """Části příkazu, které vypisují soubory do výstupu agenta."""
    stages: list[str] = []
    for pipeline in re.split(r"&&|\|\||[;\n]", without_data_heredocs(command)):
        parts = [p.strip() for p in pipeline.split("|")]
        if FILTER in pipeline or SILENT.search(parts[-1]):
            continue
        stages += [p for p in parts if PRINTS.search(p)]
    return stages


def named_files(stage: str, dirs: list[Path]) -> list[Path]:
    """Existující soubory, které část příkazu jmenuje (i vzorem s hvězdičkou)."""
    try:
        words = shlex.split(stage)
    except ValueError:
        words = stage.split()
    found: list[Path] = []
    for word in words[1:]:
        name = word.lstrip("<")
        if not name or name.startswith("-") or "\0" in name:
            continue
        for base in dirs:
            path = to_abs(name, base)
            found += path.parent.glob(path.name) if re.search(r"[*?\[]", path.name) else [path]
    return found[:MAX_FILES]


def check_read(path: Path) -> Decision:
    """Čtení souboru: zamítne soubor s tajemstvím natvrdo."""
    found = [] if SAMPLE.search(path.as_posix()) else file_secrets(path)
    if not found:
        return Decision()
    where = ", ".join(f"řádek {number} ({name})" for number, name in found[:SHOWN])
    return Decision(
        "deny",
        f"{path} obsahuje tajemství natvrdo: {where}. Výpis by ho prozradil modelu. "
        f"Vypiš ho jen přes {FILTER} (skill cteni-logu-bez-tajemstvi). "
        "Je-li to skript, tajemství do něj nepatří: ohlas to uživateli.",
    )


def check_printed(command: str, cwd: Path) -> Decision:
    """Příkaz v shellu, který by vypsal soubor s tajemstvím."""
    dirs = list(dict.fromkeys([cwd, *effective_dirs(command, cwd)]))
    for stage in printing_stages(command):
        for path in named_files(stage, dirs):
            decision = check_read(path)
            if decision.action != "allow":
                return decision
    return Decision()


def secret_problem(path: Path, rel: str) -> str:
    """Popis tajemství v souboru projektu, prázdný text bez nálezu."""
    found = [] if SAMPLE.search(rel) else file_secrets(path)
    if not found:
        return ""
    where = ", ".join(f"{number} ({name})" for number, name in found[:SHOWN])
    return (
        f"- {rel}: tajemství natvrdo na řádku {where}; do gitu nesmí, "
        "patří do vaultu nebo do proměnné prostředí"
    )
