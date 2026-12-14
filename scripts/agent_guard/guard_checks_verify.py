"""Ověření předepsaná skilly po úpravě souborů (pravidlo `verify`)."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from guard_core import GuardBase
from guard_git import rel_to_root
from guard_paths import path_rule_matches
from guard_rules import VerifyRule

SHOW_FILES = 3  # kolik upravených souborů hláška vyjmenuje


class VerifyChecks(GuardBase):
    """Proběhlo po posledních úpravách předepsané ověření?"""

    def note_verify(self, command: str, seq: int) -> None:
        """Zaznamená úspěšný příkaz, který splňuje některé ověření."""
        for skill in self.skills:
            for rule in skill.verify:
                if any(p.search(command) for p in rule.commands):
                    self.state["verify_runs"][rule.rule_id] = seq

    def _last_done(self, rule: VerifyRule) -> int:
        done = int(self.state["verify_runs"].get(rule.rule_id, 0))
        reads: list[int] = [
            s
            for p, s in self.state["read_log"]
            if any(PurePosixPath(p).full_match(os.path.expanduser(g)) for g in rule.reads)
        ]
        return max([done, *reads])

    def _matches(self, rule: VerifyRule, path: Path) -> bool:
        return any(path_rule_matches(r, path, self.root) for r in rule.paths)

    def unverified(self) -> list[str]:
        """Seznam nesplněných ověření.

        Uvádí jen soubory upravené po posledním ověření a nejvýš SHOW_FILES z nich: hláška jde
        do kontextu agenta při každém zablokování, dlouhý seznam tam jen pálí tokeny.
        """
        result = []
        for skill in self.skills:
            for rule in skill.verify:
                last = self._last_done(rule)
                edited = sorted(
                    {
                        rel_to_root(Path(p), self.root) or p
                        for p, s in self.state["edits"].items()
                        if s > last and self._matches(rule, Path(p))
                    }
                )
                if not edited:
                    continue
                files = ", ".join(edited[:SHOW_FILES])
                if len(edited) > SHOW_FILES:
                    files += f" a {len(edited) - SHOW_FILES} dalších"
                result.append(f"- {skill.rel_path}: {rule.message} (upraveno: {files})")
        return result
