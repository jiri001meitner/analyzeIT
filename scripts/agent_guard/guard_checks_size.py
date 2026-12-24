"""Limit délky souborů programu (pravidlo `max_lines`).

Soubor nad limitem nesmí vzniknout ani narůst; úprava, která ho zmenšuje,
projde (jinak by ho nešlo rozdělit). Práci nejde ukončit, dokud upravený
soubor limit nesplní. Výjimky (glob a vyšší limit) zapisuje jen uživatel do
souboru výjimek; jeho úpravu agentem strážce zamítne a změnu příkazem
nepustí do konce práce. Totéž platí pro evidenci výjimek z ruff
(`ruff-vyjimky.txt`, `guard_ruff_noqa.py`).
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from guard_agent_types import Decision
from guard_core import GuardBase
from guard_git import file_text, git_output, rel_to_root
from guard_paths import glob_matches
from guard_ruff_noqa import EXCEPTIONS as RUFF_EXCEPTIONS
from guard_rules import SizeRule, Skill

# Řádek souboru výjimek: glob a limit nebo SOURCE_WORD (zbytek za # je důvod).
EXCEPTION_FIELDS = 2
# Místo limitu: soubor smí být zdrojový, i když ho `generated_only` zakazuje.
SOURCE_WORD = "zdroj"


def line_count(text: str) -> int:
    """Počet řádků jako `wc -l` u souboru zakončeného novým řádkem."""
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


class SizeChecks(GuardBase):
    """Vynucení limitu `max_lines` ze skillu projektu."""

    def size_rule(self) -> tuple[Skill, SizeRule] | None:
        """Skill s pravidlem `max_lines` a pravidlo, má-li ho projekt."""
        return next(((s, s.size) for s in self.skills if s.size), None)

    def _exceptions(self, rule: SizeRule) -> list[tuple[str, str]]:
        """Výjimky ze souboru výjimek: řádek `<glob> <limit nebo zdroj> # důvod`."""
        found = []
        for line in file_text(self.root / rule.exceptions).splitlines():
            parts = line.split("#", 1)[0].split()
            if len(parts) == EXCEPTION_FIELDS:
                found.append((parts[0], parts[1]))
        return found

    def _exception_values(self, path: Path) -> list[str]:
        """Hodnoty výjimek (limit, nebo SOURCE_WORD), které platí pro soubor."""
        found = self.size_rule()
        rel = rel_to_root(path, self.root)
        if found is None or rel is None:
            return []
        return [v for g, v in self._exceptions(found[1]) if PurePosixPath(rel).full_match(g)]

    def is_approved_source(self, path: Path) -> bool:
        """Schválil uživatel soubor z `generated_only` jako zdrojový?"""
        return SOURCE_WORD in self._exception_values(path)

    def size_limit(self, path: Path) -> int | None:
        """Limit řádků souboru; None, když se na soubor pravidlo nevztahuje."""
        found = self.size_rule()
        if found is None:
            return None
        rule = found[1]
        if not any(glob_matches(r, path, self.root) for r in rule.paths):
            return None
        if any(glob_matches(r, path, self.root) for r in rule.exclude):
            return None
        limits = [int(v) for v in self._exception_values(path) if v.isdigit()]
        return max([rule.limit, *limits])

    def is_foreign(self, path: Path) -> bool:
        """Převzatý cizí soubor (`exclude` pravidla `max_lines`, např. kolekce
        Ansible Galaxy, `vendor/`): není náš, lintery ho nekontrolují."""
        found = self.size_rule()
        return found is not None and any(glob_matches(r, path, self.root) for r in found[1].exclude)

    def is_exceptions_file(self, path: Path) -> bool:
        """Je cesta souborem výjimek (z limitu délky nebo z ruff)?"""
        rel = rel_to_root(path, self.root)
        if rel == RUFF_EXCEPTIONS:
            return True
        found = self.size_rule()
        return found is not None and rel == found[1].exceptions

    def _advice(self) -> str:
        found = self.size_rule()
        if found is None:
            return ""
        skill, rule = found
        return f"Postup je v {skill.rel_path}. {rule.message}".strip()

    def check_size_edit(self, path: Path, result: str | None) -> Decision:
        """Zamítne úpravu souboru výjimek a úpravu, po které by soubor přerostl limit."""
        if self.is_exceptions_file(path):
            return Decision(
                "deny",
                f"Soubor výjimek ({rel_to_root(path, self.root)}) upravuje jen uživatel "
                "osobně. Navrhni mu výjimku i s důvodem, nezapisuj ji.",
            )
        limit = self.size_limit(path)
        if limit is None or result is None:
            return Decision()
        after, before = line_count(result), line_count(file_text(path))
        if after <= limit or after < before:
            return Decision()
        return Decision(
            "deny",
            f"Po úpravě by {rel_to_root(path, self.root) or path} měl {after} řádků "
            f"(limit {limit}, nyní {before}). Rozděl ho na menší moduly. {self._advice()}",
        )

    def oversized(self, paths: list[Path] | None = None) -> list[str]:
        """Upravené soubory nad limitem a změněný soubor výjimek."""
        edited = paths if paths is not None else [Path(p) for p in self.state["edits"]]
        problems = []
        for path in edited:
            rel = rel_to_root(path, self.root) or str(path)
            if self.is_exceptions_file(path):
                if git_output(self.root, "status", "--porcelain", "--", rel):
                    problems.append(
                        f"- {rel}: soubor výjimek upravuje jen uživatel; vrať změnu "
                        f"(git checkout -- {rel}) a výjimku mu navrhni"
                    )
                continue
            limit = self.size_limit(path)
            count = line_count(file_text(path))
            if limit is not None and count > limit:
                problems.append(f"- {rel}: {count} řádků, limit {limit}; rozděl na moduly")
        if problems:
            problems.append(f"  {self._advice()}")
        return problems
