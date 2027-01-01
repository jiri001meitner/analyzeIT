"""Pravidla strážce z bloku `metadata.guard` skillů (datové typy).

Modul jen popisuje pravidla; načítá je `guard_config.py` a vyhodnocuje
jádro (`guard_core.py` a jeho kontroly).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


class GuardConfigError(ValueError):
    """Chybný blok `guard:` ve frontmatteru skillu."""


@dataclass(frozen=True)
class PathRule:
    """Glob cesty (relativní ke kořeni projektu, nebo absolutní či `~/`)
    s volitelným regexem, který musí soubor obsahovat."""

    glob: str
    contains: re.Pattern[str] | None = None


@dataclass(frozen=True)
class VerifyRule:
    """Po úpravě souboru z `paths` musí úspěšně proběhnout příkaz
    odpovídající `commands`, nebo se musí přečíst soubor z `reads`."""

    rule_id: str
    paths: tuple[PathRule, ...]
    commands: tuple[re.Pattern[str], ...]
    reads: tuple[str, ...]
    message: str


@dataclass(frozen=True)
class ForeignRules:
    """Pravidla pro akce, které jdou do cizích (upstream) repozitářů."""

    own_owners: frozenset[str]
    forbid: tuple[re.Pattern[str], ...]
    confirm: bool


@dataclass(frozen=True)
class IsolateRule:
    """Příkaz odpovídající `commands` smí běžet jen přes obal `wrapper`
    (např. s limitem paměti a disku)."""

    commands: tuple[re.Pattern[str], ...]
    wrapper: re.Pattern[str]
    message: str


@dataclass(frozen=True)
class CiRule:
    """Po `git push` nejde práci ukončit, dokud CI pushnutého commitu
    neskončí úspěchem. Bez běhů CI po `settle_seconds` repozitář CI nemá.
    Změna souborů z `deploy_paths` musí být i nasazená na test."""

    settle_seconds: int
    message: str
    deploy_paths: tuple[PathRule, ...] = ()


@dataclass(frozen=True)
class SizeRule:
    """Soubor z `paths` (kromě `exclude`) má nejvýše `limit` řádků.

    Úprava, po které by soubor nad limitem nebyl menší než předtím, se
    zamítne; práci nejde ukončit, dokud upravený soubor limit nesplní.
    """

    limit: int
    paths: tuple[PathRule, ...]
    exclude: tuple[PathRule, ...]
    message: str
    exceptions: str = "modularita-vyjimky.txt"


@dataclass(frozen=True)
class GeneratedRule:
    """Soubor z `paths` smí vzniknout jen při sestavení (v `.gitignore`)
    nebo jako převzatý cizí soubor, nikdy jako zdrojový kód."""

    paths: tuple[PathRule, ...]
    message: str


@dataclass(frozen=True)
class RevisionRule:
    """Pravidla v souboru `file` mají lhůtu revize: datum ISO 8601 v první
    skupině regexu `pattern`. Po jejím uplynutí strážce akce pod skillem
    zamítne a ukáže `message` (postup revize)."""

    file: str
    pattern: re.Pattern[str]
    message: str


@dataclass(frozen=True)
class Policies:
    """Pravidla, která neplatí jen pro spouštěče skillu, ale pro celý projekt."""

    foreign: ForeignRules | None = None
    isolate: IsolateRule | None = None
    ci: CiRule | None = None
    size: SizeRule | None = None
    generated: GeneratedRule | None = None


@dataclass(frozen=True)
class GuardRules:
    """Pravidla z bloku `metadata.guard` jednoho skillu."""

    paths: tuple[PathRule, ...] = ()
    commands: tuple[re.Pattern[str], ...] = ()
    verify: tuple[VerifyRule, ...] = ()
    requires: tuple[str, ...] = ()
    revision: tuple[RevisionRule, ...] = ()
    policies: Policies = Policies()


@dataclass(frozen=True)
class Skill:
    """Skill a jeho spouštěče z frontmatteru."""

    name: str
    description: str
    rules: GuardRules = GuardRules()

    @property
    def paths(self) -> tuple[PathRule, ...]:
        """Globy souborů, jejichž úprava vyžaduje skill."""
        return self.rules.paths

    @property
    def commands(self) -> tuple[re.Pattern[str], ...]:
        """Regexy příkazů, které vyžadují skill."""
        return self.rules.commands

    @property
    def verify(self) -> tuple[VerifyRule, ...]:
        """Ověření předepsaná po úpravě souborů."""
        return self.rules.verify

    @property
    def foreign(self) -> ForeignRules | None:
        """Pravidla pro cizí repozitáře."""
        return self.rules.policies.foreign

    @property
    def isolate(self) -> IsolateRule | None:
        """Příkazy, které smí běžet jen přes obal."""
        return self.rules.policies.isolate

    @property
    def requires(self) -> tuple[str, ...]:
        """Soubory, které je nutné přečíst spolu se skillem."""
        return self.rules.requires

    @property
    def revision(self) -> tuple[RevisionRule, ...]:
        """Lhůty revize pravidel, na kterých skill stojí."""
        return self.rules.revision

    @property
    def ci(self) -> CiRule | None:
        """Čekání na CI po pushi."""
        return self.rules.policies.ci

    @property
    def size(self) -> SizeRule | None:
        """Limit délky souborů programu."""
        return self.rules.policies.size

    @property
    def generated(self) -> GeneratedRule | None:
        """Soubory, které smí vzniknout jen při sestavení."""
        return self.rules.policies.generated

    @property
    def rel_path(self) -> str:
        """Cesta k SKILL.md relativně ke kořeni projektu."""
        return f"skills/{self.name}/SKILL.md"
