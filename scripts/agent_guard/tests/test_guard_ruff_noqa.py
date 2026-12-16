"""Testy evidence výjimek z ruff (`guard_ruff_noqa`)."""

from __future__ import annotations

import importlib
import unittest

from guard_module import git, isolate_git_env, temp_dir

ruff_noqa = importlib.import_module("guard_ruff_noqa")

NOQA = "# noqa"  # skládá se, aby tento soubor sám neobsahoval výjimku


class RuffNoqaTest(unittest.TestCase):
    """Každé `noqa` musí odpovídat evidenci uživatele."""

    def setUp(self) -> None:
        isolate_git_env(self)
        self.root = temp_dir(self)
        git(self.root, "init", "-q")

    def write(self, rel: str, text: str) -> None:
        """Zapíše soubor projektu."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_unapproved_and_register(self) -> None:
        """Neschválená výjimka se ohlásí; zápis v evidenci ji povolí jen pro glob a kód."""
        self.write("tests/helper.py", f"x = 1  {NOQA}: S701,S108\n")
        gaps = ruff_noqa.noqa_gaps(self.root)
        self.assertEqual(len(gaps), 2, gaps)
        self.write(ruff_noqa.EXCEPTIONS, "tests/helper.py S701  # schválil uživatel\n")
        gaps = ruff_noqa.noqa_gaps(self.root)
        self.assertEqual(len(gaps), 1, gaps)
        self.assertIn("S108", gaps[0])

    def test_bare_and_file_level(self) -> None:
        """Holé `noqa` a výjimka pro celý soubor jsou zakázané vždy."""
        self.write(ruff_noqa.EXCEPTIONS, "a.py S101\n")
        self.write("a.py", f"# ruff: noqa: S101\nx = 1  {NOQA}\n")
        gaps = ruff_noqa.noqa_gaps(self.root)
        self.assertTrue(any("celý soubor" in g for g in gaps), gaps)
        self.assertTrue(any("holé" in g for g in gaps), gaps)

    def test_strings_and_foreign_ignored(self) -> None:
        """Text `noqa` v řetězci ani převzatý cizí kód se nepočítají."""
        self.write("a.py", f'TEXT = "{NOQA}: S603"\n')
        self.write("collections/ansible_collections/x/b.py", f"x = 1  {NOQA}: S603\n")
        self.assertEqual(ruff_noqa.noqa_gaps(self.root), [])


if __name__ == "__main__":
    unittest.main()
