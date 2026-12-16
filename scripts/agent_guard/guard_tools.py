"""Linter s pevnou verzí: prostředí podle `requirements-dev.txt` strážce.

Stejné prostředí (`~/.cache/agent-guard/venv-<otisk>`) připravuje
`check.sh` strážce, takže ruff je při kontrole strážce i projektů jedna
verze, ta, ze které vychází výčet pravidel `ruff_zaklad.toml`. Ruff ze
snapu nebo distribuce se nepoužije: s jinou verzí se mění chování pravidel.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

REQUIREMENTS = Path(__file__).resolve().parent / "requirements-dev.txt"
SETUP_TIMEOUT = 600


def venv_dir(requirements: Path = REQUIREMENTS) -> Path:
    """Adresář prostředí podle otisku souboru s verzemi (jako check.sh)."""
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()[:12]
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "agent-guard" / f"venv-{digest}"


def pinned(tool: str, requirements: Path = REQUIREMENTS) -> Path:
    """Cesta k nástroji v prostředí; prostředí při prvním použití vytvoří.

    Chyba vytvoření (např. bez sítě) vyvolá `OSError` nebo
    `subprocess.CalledProcessError`; volající ji ohlásí jako selhání kontroly.
    """
    venv = venv_dir(requirements)
    program = venv / "bin" / tool
    if not program.is_file():
        print(f"check: připravuji nástroje v {venv}", file=sys.stderr)
        venv_cmd: list[str | Path] = [sys.executable, "-m", "venv", venv]
        subprocess.run(venv_cmd, capture_output=True, check=True, timeout=SETUP_TIMEOUT)
        pip: list[str | Path] = [venv / "bin" / "pip", "install", "--quiet"]
        pip += ["--disable-pip-version-check", "-r", requirements]
        subprocess.run(pip, capture_output=True, check=True, timeout=SETUP_TIMEOUT)
    return program
