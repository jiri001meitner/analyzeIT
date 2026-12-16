#!/usr/bin/env python3
"""Kontrola, že verze v projektu jsou k dnešku nejvyšší dostupné.

    versions.py              # workflowy a requirements*.txt v pracovním adresáři
    versions.py <soubor>...  # jen vybrané soubory

Kontroluje akce GitHub Actions (`uses: vlastník/akce@verze`, nejnovější vydání
přes `gh api`) a pevné verze Pythonu (`balík==verze` v `requirements*.txt`,
nejnovější vydání přes `pip index versions`). Vrátí 1, když je něco
zastaralé nebo nejde ověřit. Postup je ve skillu `aktualni-verze`; strážce
skillů ho vyžaduje po úpravě těchto souborů.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from guard_git import run_tool

USES = re.compile(
    r"^\s*-?\s*uses:\s*['\"]?([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:/[^@\s'\"]*)?@([^\s'\"#]+)",
    re.MULTILINE,
)
PIN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]]*\])?\s*==\s*([^\s;#]+)", re.MULTILINE)
PIP_LATEST = re.compile(r"^\S+ \(([^)]+)\)", re.MULTILINE)
SHA = re.compile(r"[0-9a-f]{40}")
SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "vendor", "__pycache__"})
NETWORK_TIMEOUT = 30


def version_key(text: str) -> tuple[int, ...]:
    """Číselné části verze (`v4.1.0` → (4, 1, 0)); nečíselné části se vynechají."""
    return tuple(int(part) for part in re.findall(r"\d+", text))


def is_current(used: str, latest: str) -> bool:
    """Odpovídá použitá verze nejnovější? `v7` stačí na `v7.x.y` (plovoucí hlavní)."""
    used_key, latest_key = version_key(used), version_key(latest)
    return bool(used_key) and used_key == latest_key[: len(used_key)]


@dataclass
class Sources:
    """Zdroje nejnovějších verzí (s pamětí, každý dotaz jen jednou)."""

    cwd: Path
    cache: dict[str, str | None] = field(default_factory=dict)

    def ask(self, key: str, argv: list[str], parse: Callable[[str], str | None]) -> str | None:
        """Spustí dotaz a vrátí nejnovější verzi, nebo None, když ji nejde zjistit."""
        if key not in self.cache:
            try:
                result = run_tool(argv, self.cwd, timeout=NETWORK_TIMEOUT)
            except (OSError, subprocess.SubprocessError):
                self.cache[key] = None
            else:
                ok = result.returncode == 0
                self.cache[key] = parse(result.stdout) if ok else None
        return self.cache[key]

    def action(self, repo: str) -> str | None:
        """Tag nejnovějšího vydání akce."""
        argv = ["gh", "api", f"repos/{repo}/releases/latest", "-q", ".tag_name"]
        return self.ask(f"action:{repo}", argv, lambda out: out.strip() or None)

    def tag_sha(self, repo: str, tag: str) -> str | None:
        """Commit, na který ukazuje tag akce (pro akce připnuté na SHA)."""
        argv = ["gh", "api", f"repos/{repo}/commits/{tag}", "-q", ".sha"]
        return self.ask(f"sha:{repo}@{tag}", argv, lambda out: out.strip() or None)

    def pypi(self, name: str) -> str | None:
        """Nejnovější vydání balíku na PyPI."""

        def parse(out: str) -> str | None:
            match = PIP_LATEST.search(out)
            return match.group(1) if match else None

        argv = ["python3", "-m", "pip", "index", "versions", "--disable-pip-version-check", name]
        return self.ask(f"pypi:{name.lower()}", argv, parse)


def default_files(root: Path) -> list[Path]:
    """Workflowy a requirements*.txt projektu (bez virtuálních prostředí a závislostí)."""
    found = sorted((root / ".github" / "workflows").glob("*.y*ml"))
    for path in sorted(root.rglob("requirements*.txt")):
        if not SKIP_DIRS & set(path.relative_to(root).parts):
            found.append(path)
    return found


def check_file(path: Path, sources: Sources) -> list[str]:
    """Problémy s verzemi v jednom souboru."""
    text = path.read_text(encoding="utf-8")
    if path.name.startswith("requirements"):
        found = [(name, used, sources.pypi(name)) for name, used in PIN.findall(text)]
    else:
        found = [(repo, ref, sources.action(repo)) for repo, ref in USES.findall(text)]
    problems = []
    for name, used, latest in found:
        if latest is None:
            problems.append(f"{path}: {name} {used}: nejnovější verzi nejde zjistit")
            continue
        if SHA.fullmatch(used):
            current = used == sources.tag_sha(name, latest)
        else:
            current = is_current(used, latest)
        if not current:
            problems.append(f"{path}: {name} {used} je zastaralá, nejnovější je {latest}")
    return problems


def main(argv: list[str]) -> int:
    """Vstupní bod."""
    root = Path.cwd()
    files = [Path(a) for a in argv] or default_files(root)
    sources = Sources(root)
    problems = [p for path in files for p in check_file(path, sources)]
    for problem in problems:
        print(problem)
    if problems:
        print(
            f"versions: {len(problems)} problémů; povyš na nejnovější verzi (skill aktualni-verze)",
            file=sys.stderr,
        )
        return 1
    print(f"versions: {len(files)} souborů, vše v nejnovější verzi")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
