"""Testy strážce: příkaz, který běží jen mimo projekt (`guard_outside`)."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from guard_module import guard_outside

ROOT = Path("/srv/proj")


class OutsideTest(unittest.TestCase):
    """Rozlišení příkazu mimo projekt od příkazu, který na projekt sahá."""

    def check(self, command: str, names: list[str] | None = None) -> bool:
        """Výsledek pro kořen /srv/proj."""
        return bool(guard_outside.runs_outside(command, ROOT, names or ["a.md", "docs/a.md"]))

    def test_outside(self) -> None:
        """Začíná cd mimo projekt a projekt nezmiňuje."""
        self.assertTrue(self.check("cd /mnt/test && make check"))
        self.assertTrue(self.check("cd '/mnt/my dir' && ls; cd /tmp && ls"))

    def test_not_outside(self) -> None:
        """Bez cd, s cd do projektu, relativním cd, se zmínkou projektu nebo souboru."""
        self.assertFalse(self.check("make check"))
        self.assertFalse(self.check("cd /srv/proj/sub && ls"))
        self.assertFalse(self.check("cd /mnt && cd .. && ls"))
        self.assertFalse(self.check("cd /mnt && cd /srv/proj && ls"))
        self.assertFalse(self.check("cd /mnt && cp x /srv/proj/y"))
        self.assertFalse(self.check('cd /mnt && cp x "$CLAUDE_PROJECT_DIR"/y'))
        self.assertFalse(self.check("cd /mnt && vi a.md"))

    def test_sibling_prefix_is_outside(self) -> None:
        """Sousední adresář se stejným začátkem názvu není uvnitř projektu."""
        self.assertTrue(self.check("cd /srv/proj2 && ls"))
        self.assertFalse(self.check("cd /mnt && ls /srv/proj"))
        self.assertFalse(self.check("cd /mnt && ls /srv/proj; true"))

    def test_home_form(self) -> None:
        """Zmínka kořene přes ~ se pozná."""
        home = Path(os.path.expanduser("~"))
        root = home / "proj"
        self.assertFalse(guard_outside.runs_outside("cd /mnt && ls ~/proj/x", root, []))
        self.assertTrue(guard_outside.runs_outside("cd /mnt && ls ~/jiny", root, []))


if __name__ == "__main__":
    unittest.main()
