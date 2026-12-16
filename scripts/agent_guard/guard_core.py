"""Základ jádra strážce: stav jedné session, načtené skilly a jejich vyžádání.

Kontroly jsou v samostatných modulech (`guard_checks_*.py`) jako třídy
odvozené z `GuardBase`; celé jádro skládá `guard_session.Guard`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from guard_agent_types import Decision
from guard_paths import SKILL_DIR, path_rule_matches, real_rel, required_path
from guard_revision import revision_due
from guard_rules import Skill

MAIN_AGENT = "main"


@dataclass
class GuardBase:
    """Vyhodnocuje normalizované události jedné session."""

    root: Path
    skills: list[Skill]
    state: dict[str, Any]
    agent: str = MAIN_AGENT
    notes: list[str] = field(default_factory=list)
    # Identita session pro sdílený deník aktivity (prázdná = deník se nevede).
    session: str = ""

    @property
    def actor(self) -> str:
        """Kdo jedná: session a (pod)agent v ní."""
        return f"{self.session}/{self.agent}" if self.session else ""

    def _reads(self) -> dict[str, int]:
        reads: dict[str, int] = self.state["reads"].setdefault(self.agent, {})
        return reads

    def _file_reads(self) -> dict[str, int]:
        reads: dict[str, int] = self.state.setdefault("file_reads", {}).setdefault(self.agent, {})
        return reads

    def missing_requires(self, skill: Skill) -> list[str]:
        """Soubory z `requires`, které agent od zhuštění kontextu nepřečetl."""
        done = self._file_reads()
        return [raw for raw in skill.requires if required_path(raw, self.root) not in done]

    def _shown(self, raw: str) -> str:
        """Povinný soubor pro hlášení; leží-li v projektu, i s cestou v projektu.

        Agent, jehož nástroje čtou jen uvnitř projektu (orchestrátor), jinak
        cestu přes symlink mimo projekt (`~/weby/knowledge` → `knowledge/weby`)
        nepřečte.
        """
        rel = real_rel(Path(required_path(raw, self.root)), self.root)
        return f"{raw} = {rel}" if rel and rel != raw else raw

    def has_read(self, skill: Skill) -> bool:
        """Načetl agent skill i jeho povinné soubory od posledního zhuštění kontextu?"""
        return skill.name in self._reads() and not self.missing_requires(skill)

    def _require(self, skills: list[Skill], trigger: str) -> Decision:
        missing = [s for s in dict.fromkeys(skills) if not self.has_read(s)]
        if not missing:
            return self._revision(skills, trigger)
        lines = []
        for skill in missing:
            if skill.name not in self._reads():
                lines.append(f"- {skill.rel_path}: {skill.description[:160]}")
            lines += [
                f"- {self._shown(raw)} (povinný soubor skillu {skill.name})"
                for raw in self.missing_requires(skill)
            ]
        return Decision(
            "deny",
            (
                f"Akce spadá pod skill, který jsi v této session (od posledního zhuštění "
                f"kontextu) nenačetl celý i s povinnými soubory. Spouštěč: {trigger}\n"
                + "\n".join(lines)
                + "\n"
                "Načti celý SKILL.md (nativně jako skill, nástrojem pro čtení souboru nebo "
                "cat) i uvedené soubory, postupuj podle nich a akci zopakuj."
            ),
        )

    def _revision(self, skills: list[Skill], trigger: str) -> Decision:
        lines = []
        for skill in dict.fromkeys(skills):
            for rule in skill.revision:
                due = revision_due(rule, self.root)
                if due:
                    lines.append(f"- skill {skill.name}: {due}. {rule.message}".rstrip())
        if not lines:
            return Decision()
        return Decision(
            "deny",
            f"Pravidla, na kterých akce stojí, čekají na revizi. Spouštěč: {trigger}\n"
            + "\n".join(lines)
            + "\nNejdřív proveď revizi podle uvedeného postupu (posune datum), "
            "nebo nech uživatele lhůtu odložit; pak akci zopakuj.",
        )

    def skills_for_path(self, path: Path, extra_text: str = "") -> list[Skill]:
        """Skilly, jejichž spouštěče odpovídají cestě."""
        found = [
            s
            for s in self.skills
            if any(path_rule_matches(r, path, self.root, extra_text) for r in s.paths)
        ]
        rel = real_rel(path, self.root)
        own = SKILL_DIR.match(rel or "")
        if own and not (rel or "").endswith("/SKILL.md"):
            found += [s for s in self.skills if s.name == own.group(1)]
        return found
