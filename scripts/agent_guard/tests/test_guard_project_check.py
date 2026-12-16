"""Testy společného základu `scripts/check.sh` (`guard_project_check`)."""

from __future__ import annotations

import contextlib
import importlib
import io

from guard_case import GuardCase
from test_guard_size import SKILL_SIZE, lines

project_check = importlib.import_module("guard_project_check")


class ProjectCheckTest(GuardCase):
    """Výběr souborů, rozpoznání shellu a limit délky."""

    def test_is_shell(self) -> None:
        """Shell se pozná podle přípony nebo shebangu, Python ne."""
        cases = {"a.sh": "echo\n", "b": "#!/usr/bin/env bash\n", "c": "#!/bin/sh\n"}
        cases |= {"d": "#!/usr/bin/env python3\n", "e.py": "#!/bin/bash\n", "f": "text\n"}
        for name, text in cases.items():
            (self.project / name).write_text(text, encoding="utf-8")
        found = {n for n in cases if project_check.is_shell(self.project / n)}
        self.assertEqual(found, {"a.sh", "b", "c"})

    def test_changed_files(self) -> None:
        """Změněné i nesledované soubory, nezměněné ne."""
        (self.project / "new.py").write_text("x = 1\n", encoding="utf-8")
        changed = project_check.changed_files(self.project)
        self.assertIn("new.py", changed)
        self.assertNotIn("conf/a.conf", changed)
        self.assertIn("conf/a.conf", project_check.all_files(self.project))

    def test_size_limit(self) -> None:
        """Soubor nad limitem strážce kontrolu shodí, do limitu projde."""
        skill = self.project / "skills" / "size-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(SKILL_SIZE, encoding="utf-8")
        short, long = self.project / "ok.py", self.project / "big.py"
        short.write_text(lines(5), encoding="utf-8")
        long.write_text(lines(6), encoding="utf-8")
        skills = project_check.load_skills(self.project)
        guard = project_check.Guard(self.project, skills, project_check.empty_state())
        self.assertTrue(project_check.check_size(guard, [short]))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertFalse(project_check.check_size(guard, [long]))
        self.assertIn("big.py", err.getvalue())

    def test_foreign_files_skipped(self) -> None:
        """Převzatý soubor z `exclude` pravidla `max_lines` se nekontroluje."""
        skill = self.project / "skills" / "size-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(SKILL_SIZE, encoding="utf-8")
        vendor = self.project / "vendor" / "big.py"
        vendor.parent.mkdir()
        vendor.write_text(lines(50), encoding="utf-8")
        base = self.project / "scripts" / "agent_guard" / "ruff_zaklad.toml"
        base.parent.mkdir(parents=True)
        base.write_text("line-length = 100\n", encoding="utf-8")
        extend = 'extend = "scripts/agent_guard/ruff_zaklad.toml"\n'
        (self.project / "ruff.toml").write_text(extend, encoding="utf-8")
        self.assertTrue(project_check.lint(self.project, ["vendor/big.py"]))

    def test_ruff_gaps_fail_check(self) -> None:
        """Bez konfigurace ruff na základu kontrola projektu selže a řekne proč."""
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertFalse(project_check.lint(self.project, []))
        self.assertIn("ruff_zaklad.toml", err.getvalue())

    def test_usage(self) -> None:
        """Bez kořene nebo s neznámým přepínačem vrací 2."""
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(project_check.main([]), 2)
            self.assertEqual(project_check.main([str(self.project), "--x"]), 2)
