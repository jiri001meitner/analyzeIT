"""Testy strážce skillů: soubory, které smí vzniknout jen při sestavení."""

from __future__ import annotations

import contextlib
import importlib
import io
from pathlib import Path
from typing import Any

from guard_case import GuardCase, Session, reason
from guard_fixtures import append

guard_max_lines = importlib.import_module("guard_max_lines")

SKILL = """---
name: ts-skill
description: JavaScript jen při sestavení.
metadata:
  guard:
    max_lines:
      limit: 50
      paths: ["**/*.py"]
      exclude: ["**/vendor/**"]
    generated_only:
      paths: ["**/*.js", "**/*.mjs"]
      message: "napiš ho v TypeScriptu"
---

# TS skill
"""


class GeneratedTest(GuardCase):
    """Zdrojový JavaScript nevznikne, výstup sestavení a převzatý soubor smí."""

    def setUp(self) -> None:
        super().setUp()
        (self.project / "skills" / "ts-skill").mkdir()
        (self.project / "skills" / "ts-skill" / "SKILL.md").write_text(SKILL, encoding="utf-8")
        (self.project / ".gitignore").write_text("build/\n", encoding="utf-8")
        (self.project / "build").mkdir()
        (self.project / "vendor").mkdir()
        self.session = Session(self.project)

    def write(self, path: Path) -> dict[str, Any]:
        """Rozhodnutí o zápisu souboru nástrojem Write."""
        tool_input = {"file_path": str(path), "content": "x\n"}
        return self.session.send("PreToolUse", tool_name="Write", tool_input=tool_input)

    def command(self, rel: str) -> dict[str, Any]:
        """Příkaz vytvoří soubor; vrátí výstup hooku na konci práce."""
        self.session.bash("gen", effect=append(self.project / rel, "x\n"))
        return self.session.stop()

    def test_write_is_denied(self) -> None:
        """Nový i existující skript v JavaScriptu nástroj nezapíše."""
        out = self.write(self.project / "a.mjs")
        self.assert_denied(out)
        self.assertIn("napiš ho v TypeScriptu", reason(out))
        (self.project / "stary.js").write_text("x\n", encoding="utf-8")
        self.assert_denied(self.write(self.project / "stary.js"))
        self.assert_denied(self.write(self.project / "build" / "rucne.js"))

    def test_other_files_are_allowed(self) -> None:
        """TypeScript, převzatý soubor a soubor mimo projekt projdou."""
        self.assert_allowed(self.write(self.project / "a.ts"))
        self.assert_allowed(self.write(self.project / "vendor" / "lib.js"))
        self.assert_allowed(self.write(self.tmp / "mimo.js"))

    def test_command_source_blocks_stop(self) -> None:
        """JavaScript vytvořený příkazem mimo výstup sestavení nepustí konec práce."""
        self.assertIn("a.js: smí vzniknout jen při sestavení", str(self.command("a.js")))
        (self.project / "a.js").unlink()
        self.assertEqual(self.session.stop(), {})

    def test_build_output_passes(self) -> None:
        """Výstup sestavení v ignorovaném adresáři práci neblokuje."""
        self.assertEqual(self.command("build/a.js"), {})
        self.assertEqual(self.command("vendor/a.js"), {})

    def test_approved_source(self) -> None:
        """Soubor schválený slovem `zdroj` projde, jiný ani samotný limit ne."""
        lines = "ref/*.js zdroj  # zmrazená reference\nb.js 90  # jen limit délky\n"
        (self.project / "modularita-vyjimky.txt").write_text(lines, encoding="utf-8")
        (self.project / "ref").mkdir()
        self.assert_allowed(self.write(self.project / "ref" / "a.js"))
        self.assert_denied(self.write(self.project / "a.js"))
        self.assert_denied(self.write(self.project / "b.js"))
        self.assert_denied(self.write(self.project / "modularita-vyjimky.txt"))
        self.assertEqual(self.command("ref/a.js"), {})

    def test_cli(self) -> None:
        """Pre-commit: soubor v JavaScriptu vrátí kód 1, převzatý ne."""
        for rel in ("a.js", "b.ts", "vendor/c.js"):
            (self.project / rel).write_text("x\n", encoding="utf-8")
        root = str(self.project)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(guard_max_lines.main([root, "b.ts", "vendor/c.js"]), 0)
            self.assertEqual(guard_max_lines.main([root, "a.js"]), 1)
        self.assertIn("a.js: smí vzniknout", err.getvalue())
