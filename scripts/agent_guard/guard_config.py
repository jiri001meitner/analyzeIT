"""Načtení pravidel strážce z bloků `metadata.guard` všech skillů projektu."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from guard_frontmatter import parse_frontmatter
from guard_paths import required_path
from guard_rules import (
    CiRule,
    ForeignRules,
    GeneratedRule,
    GuardConfigError,
    GuardRules,
    IsolateRule,
    PathRule,
    Policies,
    RevisionRule,
    SizeRule,
    Skill,
    VerifyRule,
)

GUARD_KEYS = {
    "paths",
    "commands",
    "verify",
    "foreign_repos",
    "isolate",
    "requires",
    "ci_after_push",
    "max_lines",
    "generated_only",
    "revision",
}


def _paths(raw: Any, where: str) -> tuple[PathRule, ...]:
    rules: list[PathRule] = []
    for item in raw or []:
        if isinstance(item, str):
            rules.append(PathRule(item))
        elif isinstance(item, dict) and isinstance(item.get("glob"), str):
            contains = item.get("contains")
            rules.append(PathRule(item["glob"], re.compile(contains) if contains else None))
        else:
            raise GuardConfigError(f"{where}: neplatná položka paths: {item!r}")
    return tuple(rules)


def _regexes(raw: Any, flags: int = 0) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(str(item), flags) for item in raw or [])


def _verify(name: str, raw: Any, where: str) -> tuple[VerifyRule, ...]:
    rules = []
    for index, item in enumerate(raw or []):
        if not item.get("commands") and not item.get("reads"):
            raise GuardConfigError(f"{where}: verify[{index}] bez commands i reads")
        rules.append(
            VerifyRule(
                rule_id=f"{name}#{index}",
                paths=_paths(item.get("paths"), where),
                commands=_regexes(item.get("commands")),
                reads=tuple(str(r) for r in item.get("reads") or []),
                message=str(item.get("message", "")),
            )
        )
    return tuple(rules)


def _foreign(raw: Any) -> ForeignRules | None:
    if not raw:
        return None
    return ForeignRules(
        own_owners=frozenset(str(o).lower() for o in raw.get("own_owners") or []),
        forbid=_regexes(raw.get("forbid"), re.IGNORECASE),
        confirm=bool(raw.get("confirm", True)),
    )


def _isolate(raw: Any, where: str) -> IsolateRule | None:
    if not raw:
        return None
    if not raw.get("commands") or not raw.get("wrapper"):
        raise GuardConfigError(f"{where}: isolate potřebuje commands i wrapper")
    return IsolateRule(
        commands=_regexes(raw["commands"]),
        wrapper=re.compile(str(raw["wrapper"])),
        message=str(raw.get("message", "")),
    )


def _ci(raw: Any, where: str) -> CiRule | None:
    if not raw:
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("settle_seconds"), int):
        raise GuardConfigError(f"{where}: ci_after_push potřebuje settle_seconds (číslo)")
    return CiRule(
        settle_seconds=raw["settle_seconds"],
        message=str(raw.get("message", "")),
        deploy_paths=_paths(raw.get("deploy_paths"), where),
    )


def _size(raw: Any, where: str) -> SizeRule | None:
    if not raw:
        return None
    limit = raw.get("limit") if isinstance(raw, dict) else None
    if not isinstance(limit, int) or limit < 1 or not raw.get("paths"):
        raise GuardConfigError(f"{where}: max_lines potřebuje limit (kladné číslo) a paths")
    return SizeRule(
        limit=limit,
        paths=_paths(raw["paths"], where),
        exclude=_paths(raw.get("exclude"), where),
        message=str(raw.get("message", "")),
        exceptions=str(raw.get("exceptions") or "modularita-vyjimky.txt"),
    )


def _generated(raw: Any, where: str) -> GeneratedRule | None:
    if not raw:
        return None
    if not isinstance(raw, dict) or not raw.get("paths"):
        raise GuardConfigError(f"{where}: generated_only potřebuje paths")
    return GeneratedRule(_paths(raw["paths"], where), str(raw.get("message", "")))


def _revision(raw: Any, where: str) -> tuple[RevisionRule, ...]:
    rules = []
    for item in [raw] if isinstance(raw, dict) else raw or []:
        if not isinstance(item, dict) or not item.get("file") or not item.get("pattern"):
            raise GuardConfigError(f"{where}: revision potřebuje file a pattern")
        pattern = re.compile(str(item["pattern"]))
        if pattern.groups < 1:
            raise GuardConfigError(f"{where}: revision.pattern musí zachytit datum skupinou")
        rules.append(RevisionRule(str(item["file"]), pattern, str(item.get("message", ""))))
    return tuple(rules)


def skill_from_frontmatter(name: str, data: dict[str, Any], where: str) -> Skill:
    """Sestaví Skill z frontmatteru; blok `guard` je povinný (i prázdný)."""
    if "guard" not in data:
        raise GuardConfigError(f"{where}: chybí blok metadata.guard (spouštěče skillu)")
    guard = data["guard"] or {}
    if not isinstance(guard, dict):
        raise GuardConfigError(f"{where}: guard není mapa")
    unknown = set(guard) - GUARD_KEYS
    if unknown:
        raise GuardConfigError(f"{where}: neznámé klíče guard: {sorted(unknown)}")
    return Skill(
        name=name,
        description=str(data.get("description", "")),
        rules=GuardRules(
            paths=_paths(guard.get("paths"), where),
            commands=_regexes(guard.get("commands")),
            verify=_verify(name, guard.get("verify"), where),
            requires=tuple(str(r) for r in guard.get("requires") or []),
            revision=_revision(guard.get("revision"), where),
            policies=Policies(
                foreign=_foreign(guard.get("foreign_repos")),
                isolate=_isolate(guard.get("isolate"), where),
                ci=_ci(guard.get("ci_after_push"), where),
                size=_size(guard.get("max_lines"), where),
                generated=_generated(guard.get("generated_only"), where),
            ),
        ),
    )


def load_skills(root: Path) -> list[Skill]:
    """Načte spouštěče všech skillů projektu."""
    skills = []
    for skill_md in sorted(root.glob("skills/*/SKILL.md")):
        where = str(skill_md.relative_to(root))
        data = parse_frontmatter(skill_md.read_text(encoding="utf-8"), where)
        name = skill_md.parent.name
        if data.get("name") != name:
            raise GuardConfigError(f"{where}: name se neshoduje s adresářem")
        skill = skill_from_frontmatter(name, data, where)
        files = [("requires", raw) for raw in skill.requires]
        files += [("revision", rule.file) for rule in skill.revision]
        for key, raw in files:
            if not Path(required_path(raw, root)).is_file():
                raise GuardConfigError(f"{where}: {key} {raw} neexistuje")
        skills.append(skill)
    return skills
