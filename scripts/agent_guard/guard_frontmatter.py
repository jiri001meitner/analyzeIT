"""Frontmatter `SKILL.md`: platný YAML jen s poli specifikace Agent Skills."""

from __future__ import annotations

from typing import Any

import yaml
from guard_rules import GuardConfigError

# Pole frontmatteru podle specifikace Agent Skills (https://agentskills.io/specification).
FRONTMATTER_FIELDS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}


def parse_frontmatter(text: str, where: str) -> dict[str, Any]:
    """Vrátí `name`, `description` a `guard` z frontmatteru SKILL.md.

    Frontmatter musí být platný YAML jen s poli specifikace Agent Skills,
    jinak ho nativní načítání skillů (Claude Code, Codex, Gemini) nebo
    validátor `skills-ref` může odmítnout. Blok strážce je proto
    v `metadata.guard`; `guard` na nejvyšší úrovni je chyba.
    """
    if not text.startswith("---\n"):
        raise GuardConfigError(f"{where}: chybí frontmatter")
    end = text.find("\n---", 4)
    if end < 0:
        raise GuardConfigError(f"{where}: neukončený frontmatter")
    try:
        parsed = yaml.safe_load(text[4:end])
    except yaml.YAMLError as exc:
        raise GuardConfigError(f"{where}: frontmatter není platný YAML: {exc}") from exc
    if not isinstance(parsed, dict):
        raise GuardConfigError(f"{where}: frontmatter není mapa")
    unknown = set(parsed) - FRONTMATTER_FIELDS
    if unknown:
        raise GuardConfigError(
            f"{where}: pole mimo specifikaci Agent Skills: {sorted(unknown)}"
            + (" (blok guard patří pod metadata)" if "guard" in unknown else "")
        )
    metadata = parsed.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise GuardConfigError(f"{where}: metadata nejsou mapa")
    data: dict[str, Any] = {k: v for k, v in parsed.items() if k != "metadata"}
    if "guard" in metadata:
        data["guard"] = metadata["guard"]
    return data
