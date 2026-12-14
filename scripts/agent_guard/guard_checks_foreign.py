"""Kontroly příkazů: obal s limity (`isolate`) a akce do cizích repozitářů."""

from __future__ import annotations

from pathlib import Path

from guard_agent_types import Decision
from guard_core import GuardBase
from guard_heredoc import without_data_heredocs
from guard_outgoing import outgoing_targets, outgoing_texts, publishes
from guard_rules import Skill


class ForeignChecks(GuardBase):
    """Pravidla `isolate` a `foreign_repos`."""

    def check_isolate(self, command: str) -> Decision:
        """Náročný příkaz musí běžet přes obal s limity (pravidlo `isolate`)."""
        command = without_data_heredocs(command)
        for skill in self.skills:
            rule = skill.isolate
            if (
                rule
                and any(p.search(command) for p in rule.commands)
                and not rule.wrapper.search(command)
            ):
                return Decision(
                    "deny",
                    (
                        f"Příkaz musí běžet přes obal podle {skill.rel_path}"
                        f"{': ' + rule.message if rule.message else ''}"
                    ),
                )
        return Decision()

    def check_foreign(self, command: str, cwd: Path) -> Decision:
        """Commit, push, PR či komentář do cizího repozitáře."""
        rules = [s for s in self.skills if s.foreign]
        if not rules:
            return Decision()
        own = frozenset().union(*(s.foreign.own_owners for s in rules if s.foreign))
        targets = outgoing_targets(command, cwd, own)
        if not targets:
            return Decision()
        decision = self._require(rules, f"akce do cizího repozitáře ({', '.join(targets)})")
        if decision.action != "allow":
            return decision
        problem = self.forbidden_text(command, cwd, rules)
        if problem:
            return Decision("deny", problem)
        if publishes(command) and any(s.foreign and s.foreign.confirm for s in rules):
            return Decision(
                "ask",
                (
                    f"Odesílá se do cizího projektu ({', '.join(targets)}). Uživatel musí "
                    "schválit text a příkaz (skill prispivani-do-cizich-projektu, krok 3)."
                ),
            )
        return Decision()

    @staticmethod
    def forbidden_text(command: str, cwd: Path, rules: list[Skill]) -> str:
        """Důvod zamítnutí, pokud odesílaný text nejde ověřit nebo obsahuje zakázané."""
        texts, unresolved = outgoing_texts(command, cwd)
        if unresolved:
            return (
                "Text odesílaný do cizího repozitáře nejde zkontrolovat, soubor "
                f"{', '.join(unresolved)} nejde najít. Uveď cestu bez shellových "
                "proměnných (absolutní nebo relativní k pracovnímu adresáři)."
            )
        for skill in rules:
            patterns = skill.foreign.forbid if skill.foreign else ()
            for pattern in patterns:
                for text in texts:
                    hit = pattern.search(text)
                    if hit:
                        return (
                            f"Text pro cizí repozitář obsahuje zakázané `{hit.group(0)}` "
                            f"(pravidlo {skill.rel_path}). Odstraň ho, včetně textu, "
                            "který přidává nástroj automaticky."
                        )
        return ""
