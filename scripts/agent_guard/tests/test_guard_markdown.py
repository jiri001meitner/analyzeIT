"""Testy kontroly Markdownu skillů (`guard_markdown`).

Místo mdl běží náhradní skript v `PATH`, testy proto nepotřebují mdl
v CI cílových projektů. Hlásí řádky se slovem BAD a styl z `--style`.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

markdown = importlib.import_module("guard_markdown")

FAKE_MDL = """#!/usr/bin/env bash
set -Eeuo pipefail
if [[ "$1" == --style ]]; then echo "style $2" >&2; fi
file="${!#}"
if grep -q BAD "$file"; then
  grep -n BAD "$file" | cut -d: -f1 | while read -r n; do echo "$file:$n: MD999 Bad"; done
  echo "Further documentation is available for these failures:"
  exit 1
fi
"""
SKILL = "---\nname: x\ndescription: BAD in header\nmetadata:\n  guard: {}\n---\n\n# X\n\n"


class MarkdownTest(unittest.TestCase):
    """Odříznutí hlavičky, přepočet řádků a spuštění mdl."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="guard-md-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "mdl"
        fake.write_text(FAKE_MDL, encoding="utf-8")
        fake.chmod(0o755)
        path = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
        patcher = mock.patch.dict(os.environ, {"PATH": path})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_skill(self, body: str) -> str:
        """Zapíše skill s hlavičkou a tělem; vrátí relativní cestu."""
        rel = "skills/x/SKILL.md"
        (self.root / "skills" / "x").mkdir(parents=True)
        (self.root / rel).write_text(SKILL + body, encoding="utf-8")
        return rel

    def test_split_front_matter(self) -> None:
        """Hlavička i prázdné řádky za ní se odříznou, bez hlavičky nic."""
        body, offset = markdown.split_front_matter(SKILL + "text\n")
        self.assertEqual((body, offset), ("# X\n\ntext\n", 7))
        self.assertEqual(markdown.split_front_matter("\n# A\n"), ("\n# A\n", 0))
        self.assertEqual(markdown.split_front_matter("---\nname: x\n"), ("---\nname: x\n", 0))

    def test_is_skill(self) -> None:
        """Jen SKILL.md přímo v adresáři skillu."""
        self.assertTrue(markdown.is_skill("skills/x/SKILL.md"))
        for rel in ("skills/INDEX.md", "README.md", "a/skills/x/SKILL.md", "skills/x/y/SKILL.md"):
            self.assertFalse(markdown.is_skill(rel), rel)

    def test_clean_skill_passes(self) -> None:
        """Chyba jen v hlavičce mdl nevidí, čisté tělo projde."""
        rel = self.write_skill("text\n")
        self.assertTrue(markdown.lint_skills(self.root, [rel, "README.md"]))

    def test_problem_line_maps_to_file(self) -> None:
        """Nález v těle se hlásí s cestou a řádkem celého souboru."""
        rel = self.write_skill("ok\nBAD\n")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertFalse(markdown.lint_skills(self.root, [rel]))
        self.assertIn("skills/x/SKILL.md:11: MD999 Bad", err.getvalue())
        self.assertNotIn("Further documentation", err.getvalue())

    def test_project_style(self) -> None:
        """Styl `.mdl_style.rb` jde přes --style, s `.mdlrc` ho mdl najde sám."""
        (self.root / ".mdl_style.rb").write_text("all\n", encoding="utf-8")
        self.assertEqual(markdown.mdl_command(self.root)[1], "--style")
        (self.root / ".mdlrc").write_text("style 'x'\n", encoding="utf-8")
        self.assertEqual(markdown.mdl_command(self.root), ["mdl"])

    def test_shared_copy_skipped(self) -> None:
        """Kopie sdíleného skillu se v cíli přeskočí, v linuxadm kontroluje."""
        rel = "skills/modularita/SKILL.md"
        (self.root / "skills" / "modularita").mkdir(parents=True)
        (self.root / rel).write_text(SKILL + "BAD\n", encoding="utf-8")
        self.assertTrue(markdown.lint_skills(self.root, [rel]))
        marker = self.root / "scripts" / "agent_guard" / "rozvoz.py"
        marker.parent.mkdir(parents=True)
        marker.write_text("", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(markdown.lint_skills(self.root, [rel]))

    def test_missing_mdl_fails(self) -> None:
        """Bez mdl kontrola selže, nevydává falešný úspěch."""
        rel = self.write_skill("text\n")
        with (
            mock.patch.dict(os.environ, {"PATH": str(self.root / "nic")}),
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            self.assertFalse(markdown.lint_skills(self.root, [rel]))
        self.assertIn("mdl nejde spustit", err.getvalue())


if __name__ == "__main__":
    unittest.main()
