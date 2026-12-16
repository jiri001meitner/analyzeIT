"""Kontrola konfigurace ruff projektu proti společnému základu.

Každý projekt s Pythonem (strážce je v Pythonu, tedy každý) má v kořeni
verzovanou konfiguraci ruff (`ruff.toml`, `.ruff.toml` nebo `[tool.ruff]`
v `pyproject.toml`), která převezme společný základ
`scripts/agent_guard/ruff_zaklad.toml` přes `extend`. Projekt smí pravidla
jen přidávat (`[lint] extend-select`); povolené klíče jsou výčtem (ALLOWED),
ostatní se hlásí. Totéž platí pro každou
vnořenou konfiguraci ruff v repozitáři (např. aplikace v roli), kromě
převzatého cizího kódu. Jedinou výjimku základu (S101 v testech) schválil
uživatel; výjimky `noqa` hlídá `guard_ruff_noqa.py` proti jeho evidenci
(skill `zakladani-repozitare`, oddíl 3).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from guard_git import git_output
from guard_ruff_noqa import noqa_gaps

BASE = "scripts/agent_guard/ruff_zaklad.toml"
CONFIGS = ("ruff.toml", ".ruff.toml", "pyproject.toml")
# Povolené klíče (vše ostatní se hlásí): převzetí základu, kořen pro řazení
# importů, přidání souborů a pravidel, nastavení formátovače a řazení importů.
# Zakázané je vše, co může kontrolu oslabit: select/ignore, vyloučení souborů,
# per-file-ignores, line-length, target-version (méně pravidel UP), builtins
# (F821), nastavení pluginů jako lint.flake8-bandit (např. vypne S108).
ALLOWED = frozenset({"extend", "src", "extend-include", "namespace-packages", "lint", "format"})
ALLOWED_LINT = frozenset({"extend-select", "isort"})
# převzatý cizí kód: stejné cesty jako extend-exclude základu
FOREIGN = ("collections/ansible_collections/",)
FIX = f'kořenový ruff.toml s extend = "{BASE}"'


def ruff_section(path: Path) -> dict[str, object] | None:
    """Sekce ruff souboru: celý ruff.toml, u pyproject.toml `[tool.ruff]`."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if path.name != "pyproject.toml":
        return data
    tool = data.get("tool")
    section = tool.get("ruff") if isinstance(tool, dict) else None
    return section if isinstance(section, dict) else None


def all_configs(root: Path) -> list[str]:
    """Všechny konfigurace ruff projektu (i nesledované) mimo převzatý cizí kód."""
    patterns = [f"*{name}" for name in CONFIGS]
    listed = git_output(
        root, "ls-files", "--cached", "--others", "--exclude-standard", "--", *patterns
    )
    return sorted(
        {
            rel
            for rel in (listed or "").splitlines()
            if Path(rel).name in CONFIGS and not rel.startswith(FOREIGN)
        }
    )


def base_ignored(root: Path) -> list[str]:
    """Pravidla, která základ výslovně vypíná (`[lint] ignore`)."""
    try:
        lint = tomllib.loads((root / BASE).read_text(encoding="utf-8")).get("lint")
    except (OSError, tomllib.TOMLDecodeError):
        return []
    ignored = lint.get("ignore") if isinstance(lint, dict) else None
    return [str(code) for code in ignored] if isinstance(ignored, list) else []


def revived(root: Path, lint: dict[str, object]) -> list[str]:
    """Výběry `extend-select`, které by znovu zapnuly pravidlo vypnuté v základu.

    Ruff bere výběr projektu až po základu, takže např. `S` vrátí i S603.
    """
    chosen = lint.get("extend-select")
    codes = [str(code) for code in chosen] if isinstance(chosen, list) else []
    ignored = base_ignored(root)
    return sorted(
        code for code in codes if code == "ALL" or any(rule.startswith(code) for rule in ignored)
    )


def file_gaps(root: Path, path: Path, section: dict[str, object]) -> list[str]:
    """Převzetí základu a zákaz oslabení v jedné konfiguraci."""
    name = path.relative_to(root).as_posix()
    gaps = []
    extend = section.get("extend")
    if not isinstance(extend, str) or (path.parent / extend).resolve() != (root / BASE).resolve():
        gaps.append(f"{name} nepřebírá základ ruff (extend na {BASE})")
    lint = section.get("lint")
    weakening = sorted(set(section) - ALLOWED)
    if isinstance(lint, dict):
        weakening += sorted(f"lint.{key}" for key in set(lint) - ALLOWED_LINT)
    if weakening:
        gaps.append(f"{name} oslabuje základ ruff: {', '.join(weakening)}")
    again = revived(root, lint) if isinstance(lint, dict) else []
    if again:
        gaps.append(
            f"{name} znovu zapíná pravidla vypnutá v základu ({', '.join(base_ignored(root))}):"
            f" extend-select {', '.join(again)}; vyber konkrétní pravidla"
        )
    return gaps


def config_gaps(root: Path) -> list[str]:
    """Co konfiguraci ruff projektu chybí nebo co oslabuje základ.

    Kontroluje každý soubor `ruff.toml`, `.ruff.toml` i `[tool.ruff]`
    v `pyproject.toml` v celém projektu (ruff bere v adresáři `.ruff.toml`
    přednostně, žádný proto nesmí uniknout). V kořeni musí být aspoň jeden.
    """
    gaps = [] if (root / BASE).is_file() else [f"chybí {BASE} (rozvoz.py)"]
    try:
        read = [(root / rel, ruff_section(root / rel)) for rel in all_configs(root)]
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [*gaps, f"konfigurace ruff nejde přečíst ({exc})"]
    found = [(path, section) for path, section in read if section is not None]
    if not any(path.parent == root for path, _ in found):
        gaps.append(f"konfigurace ruff ({FIX})")
    for path, section in found:
        gaps.extend(file_gaps(root, path, section))
    return gaps


def ruff_gaps(root: Path) -> list[str]:
    """Konfigurace ruff na základu a jen schválené výjimky `noqa`."""
    return config_gaps(root) + noqa_gaps(root)
