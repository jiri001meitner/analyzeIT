"""Rozpoznání tajemství zapsaných natvrdo v souboru (heslo, token, klíč API).

Nálezy nesou jen řádek a název, nikdy hodnotu: výstup strážce jde do kontextu
modelu. Rozpoznává se tajemství podle tvaru (známé předpony, soukromý klíč)
a podle názvu proměnné s náhodně vypadající hodnotou.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

MAX_BYTES = 1_000_000
MIN_LENGTH = 16
MIN_ENTROPY = 3.3
MIN_ENV_LENGTH = 6

KNOWN = re.compile(
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"
    r"|\bGOCSPX-[\w-]{20,}|\b1//0[\w-]{40,}|\bAIza[\w-]{35}"
    r"|\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_\w{40,}|\bglpat-[\w-]{20}"
    r"|\bsk-(?:ant|proj)-[\w-]{20,}|\bAKIA[A-Z0-9]{16}\b|\bxox[abprs]-[\w-]{20,}"
)
ASSIGNED = re.compile(
    r"""^[\s"'-]*(?:(?:export|readonly|local|const|let|var|declare)\s+)*
    (?P<name>[\w.-]*(?:secret|token|passw|passphrase|api_?key|private_?key|heslo)[\w.-]*)
    ["']?\s*(?::=|[:=])\s*(?P<quote>["']?)(?P<value>[A-Za-z0-9/_+.=!@\#%^*~-]+)(?P=quote)
    \s*(?:[;,)]|\#.*)?\s*$""",
    re.IGNORECASE | re.VERBOSE,
)


# Cesta k souboru s tajemstvím (`HMAC_SECRET_FILE`), ne tajemství.
PATH_NAME = re.compile(r"[_-](?:file|path|dir)$", re.IGNORECASE)
# Odkaz na jinou hodnotu v kódu (`cfg.TokenV2`), ne tajemství.
REFERENCE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")


def looks_random(value: str) -> bool:
    """Hodnota vypadá jako vygenerovaná: délka, písmena i číslice, entropie."""
    if len(value) < MIN_LENGTH or not re.search(r"\d", value) or not re.search(r"[A-Za-z]", value):
        return False
    counts = Counter(value).values()
    return -sum(n / len(value) * math.log2(n / len(value)) for n in counts) >= MIN_ENTROPY


def find_secrets(text: str, env: bool = False) -> list[tuple[int, str]]:
    """Řádky s tajemstvím jako (číslo řádku, název); hodnota se nevrací.

    `env`: v souboru `.env` je tajemstvím i slabé heslo.
    """
    found: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), 1):
        assigned = ASSIGNED.match(line[:1000])
        value = assigned["value"] if assigned else ""
        weak = env and len(value) >= MIN_ENV_LENGTH
        reference = assigned and not assigned["quote"] and REFERENCE.fullmatch(value)
        named = assigned and not PATH_NAME.search(assigned["name"])
        if assigned and named and not reference and (weak or looks_random(value)):
            found.append((number, assigned["name"]))
        elif KNOWN.search(line[:4000]):
            found.append((number, "klíč známého tvaru"))
    return found


def file_secrets(path: Path) -> list[tuple[int, str]]:
    """Tajemství v souboru; nečitelný, binární a velký soubor nemá nálezy."""
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return []
        env = path.name == ".env" or path.name.startswith(".env.") or path.suffix == ".env"
        return find_secrets(path.read_text(encoding="utf-8"), env)
    except (OSError, UnicodeDecodeError):
        return []
