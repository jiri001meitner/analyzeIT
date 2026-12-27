"""Soubory, které smí vzniknout jen při sestavení (pravidlo `generated_only`).

Zdrojový kód je v TypeScriptu (skill `typescript`). JavaScript je v projektu
jen jako výstup sestavení, který git ignoruje, nebo jako převzatý cizí soubor
(`exclude` pravidla `max_lines`, např. `vendor/`), anebo ho uživatel schválil
řádkem `<glob> zdroj # důvod` v souboru výjimek. Zápis nástrojem se zamítne
i v ignorovaném adresáři: výstup sestavení se nepíše ručně.
"""

from __future__ import annotations

from pathlib import Path

from guard_agent_types import Decision
from guard_checks_secrets import secret_problem
from guard_checks_size import SizeChecks
from guard_git import git_output, rel_to_root
from guard_paths import glob_matches
from guard_rules import GeneratedRule, Skill


class GeneratedChecks(SizeChecks):
    """Vynucení `generated_only` a společné kontroly souborů s limitem délky."""

    def generated_rule(self) -> tuple[Skill, GeneratedRule] | None:
        """Skill s pravidlem `generated_only` a pravidlo, má-li ho projekt."""
        return next(((s, s.generated) for s in self.skills if s.generated), None)

    def _is_generated_only(self, path: Path) -> bool:
        found = self.generated_rule()
        return (
            found is not None
            and any(glob_matches(r, path, self.root) for r in found[1].paths)
            and not self.is_foreign(path)
            and not self.is_approved_source(path)
        )

    def _generated_advice(self) -> str:
        found = self.generated_rule()
        return f"{found[1].message} Postup je v {found[0].rel_path}." if found else ""

    def check_file_edit(self, path: Path, result: str | None) -> Decision:
        """Zamítne zápis souboru, který smí vzniknout jen sestavením, a soubor nad limitem."""
        if self._is_generated_only(path):
            return Decision(
                "deny",
                f"{rel_to_root(path, self.root)}: takový soubor smí vzniknout jen při sestavení. "
                + self._generated_advice(),
            )
        return self.check_size_edit(path, result)

    def file_problems(self, paths: list[Path] | None = None) -> list[str]:
        """Upravené soubory nad limitem, zdrojové místo generovaných a s tajemstvím."""
        edited = paths if paths is not None else [Path(p) for p in self.state["edits"]]
        found = [
            f"- {rel_to_root(path, self.root)}: smí vzniknout jen při sestavení (v .gitignore)"
            for path in edited
            if self._is_generated_only(path) and path.is_file() and not self._ignored(path)
        ]
        if found:
            found.append(f"  {self._generated_advice()}")
        return self.oversized(paths) + found + self._with_secrets(edited)

    def _with_secrets(self, edited: list[Path]) -> list[str]:
        """Soubory projektu s tajemstvím natvrdo, které git neignoruje."""
        problems = []
        for path in edited:
            rel = rel_to_root(path, self.root)
            problem = secret_problem(path, rel) if rel and not self.is_foreign(path) else ""
            if problem and not self._ignored(path):
                problems.append(problem)
        return problems

    def _ignored(self, path: Path) -> bool:
        """Ignoruje git soubor (výstup sestavení)? Sledovaný soubor ne."""
        rel = rel_to_root(path, self.root) or ""
        return bool(git_output(self.root, "check-ignore", "--", rel))
