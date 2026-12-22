"""Testy kontroly Markdownu (`guard_markdown`).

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
dir="${!#}"
if grep -rq BAD "$dir"; then
  grep -rn BAD "$dir" | while IFS=: read -r f n _; do echo "$f:$n: MD999 Bad"; done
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

    def test_title_counts_as_heading(self) -> None:
        """Hlavička s `title:` dá zástupný H1, posun řádků sedí, jinak beze změny."""
        page = "---\ntitle: T\nx: 1\n---\n\ntext\n"
        body, offsets = markdown.with_title(page)
        self.assertEqual((body, offsets), (markdown.TITLE_HEADING + "text\n", (5, 2, 2)))
        self.assertEqual(markdown.with_title(SKILL + "t\n"), ("# X\n\nt\n", (7, 0, 0)))
        self.assertEqual(markdown.with_title("---\nmeta:\n  title: T\n---\nt\n")[1][2], 0)
        self.assertEqual(markdown.with_title(page, "# A\n\n## B\n\n")[1], (5, 4, 2))
        own = "---\ntitle: T\n---\n\n# Vlastní\n"
        self.assertEqual(markdown.with_title(own), ("# Vlastní\n", (4, 0, 2)))
        code = "---\ntitle: T\n---\n\n```bash\n# komentář\n```\n"
        self.assertEqual(markdown.with_title(code)[1], (4, 2, 2))

    def test_title_heading_finding_maps_to_title_line(self) -> None:
        """Nález na zástupném nadpisu se hlásí na řádku titulku v hlavičce."""
        temp = Path("kopie")
        out = f"{temp}/a.md:1: MD025 Multiple\n{temp}/a.md:4: MD999 Bad\n"
        found = markdown.map_report(out, temp, {"a.md": (5, 2, 2)})
        self.assertEqual(found, ["a.md:2: MD025 Multiple", "a.md:7: MD999 Bad"])

    def test_template_headings_from_nearest_file(self) -> None:
        """Nadpisy šablony z nejbližšího `.mdl_sablona`, komentáře se vynechají."""
        (self.root / "c" / "d").mkdir(parents=True)
        spec = "Lokalita leží pod H2 šablony.\n# Titulek\n## Úvod\n"
        (self.root / "c" / markdown.TEMPLATE_FILE).write_text(spec, encoding="utf-8")
        found = markdown.template_headings(self.root, "c/d/x.md")
        self.assertEqual(found, "# Titulek\n\n## Úvod\n\n")
        self.assertEqual(markdown.template_headings(self.root, "x.md"), "")

    def test_is_markdown(self) -> None:
        """Každý soubor .md (i .markdown), ne jiné přípony."""
        for rel in ("README.md", "skills/x/SKILL.md", "a/b/C.MD", "x.markdown"):
            self.assertTrue(markdown.is_markdown(rel), rel)
        for rel in ("x.txt", "md", "x.md.j2"):
            self.assertFalse(markdown.is_markdown(rel), rel)

    def test_clean_skill_passes(self) -> None:
        """Chyba jen v hlavičce mdl nevidí, čisté tělo projde."""
        rel = self.write_skill("text\n")
        (self.root / "README.md").write_text("# R\n", encoding="utf-8")
        self.assertTrue(markdown.lint_markdown(self.root, [rel, "README.md"]))

    def test_problem_line_maps_to_file(self) -> None:
        """Nález v těle se hlásí s cestou a řádkem celého souboru."""
        rel = self.write_skill("ok\nBAD\n")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertFalse(markdown.lint_markdown(self.root, [rel]))
        self.assertIn("skills/x/SKILL.md:11: MD999 Bad", err.getvalue())
        self.assertNotIn("Further documentation", err.getvalue())

    def test_every_markdown_file_checked(self) -> None:
        """README, znalosti i stránky s hlavičkou, ne jen SKILL.md."""
        (self.root / "docs").mkdir()
        (self.root / "README.md").write_text("# R\nBAD\n", encoding="utf-8")
        (self.root / "docs" / "a.md").write_text("---\ntitle: BAD\n---\n# A\nBAD\n")
        (self.root / "x.txt").write_text("BAD\n", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertFalse(markdown.lint_markdown(self.root, ["README.md", "docs/a.md", "x.txt"]))
        self.assertIn("README.md:2: MD999 Bad", err.getvalue())
        self.assertIn("docs/a.md:5: MD999 Bad", err.getvalue())
        self.assertNotIn("docs/a.md:2:", err.getvalue())
        self.assertNotIn("x.txt", err.getvalue())

    def test_shared_style_without_project_style(self) -> None:
        """Projekt bez vlastního stylu dostane společný styl strážce."""
        self.assertEqual(
            markdown.mdl_command(self.root), ["mdl", "--style", str(markdown.SHARED_STYLE)]
        )
        self.assertTrue(markdown.SHARED_STYLE.is_file())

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
        self.assertTrue(markdown.lint_markdown(self.root, [rel]))
        marker = self.root / "scripts" / "agent_guard" / "rozvoz.py"
        marker.parent.mkdir(parents=True)
        marker.write_text("", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(markdown.lint_markdown(self.root, [rel]))

    def test_missing_mdl_fails(self) -> None:
        """Bez mdl kontrola selže, nevydává falešný úspěch."""
        rel = self.write_skill("text\n")
        with (
            mock.patch.dict(os.environ, {"PATH": str(self.root / "nic")}),
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            self.assertFalse(markdown.lint_markdown(self.root, [rel]))
        self.assertIn("mdl nejde spustit", err.getvalue())


if __name__ == "__main__":
    unittest.main()
