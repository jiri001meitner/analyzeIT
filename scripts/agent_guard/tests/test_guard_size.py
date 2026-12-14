"""Testy strážce skillů: limit délky souborů programu (`max_lines`)."""

from __future__ import annotations

import contextlib
import importlib
import io
from typing import Any

from guard_case import GuardCase, Session, denied
from guard_fixtures import append

guard_max_lines = importlib.import_module("guard_max_lines")

SKILL_SIZE = """---
name: size-skill
description: Soubor programu nejvýše 5 řádků.
metadata:
  guard:
    max_lines:
      limit: 5
      exceptions: "vyjimky.txt"
      message: "rozděl"
      paths: ["**/*.py"]
      exclude: ["**/vendor/**"]
---

# Size skill
"""


def lines(count: int) -> str:
    """Text s daným počtem řádků."""
    return "".join(f"r{i}\n" for i in range(count))


class SizeTest(GuardCase):
    """Soubor nad limitem nevznikne a nedá se dokončit práce s ním."""

    def setUp(self) -> None:
        super().setUp()
        (self.project / "skills" / "size-skill").mkdir()
        (self.project / "skills" / "size-skill" / "SKILL.md").write_text(
            SKILL_SIZE, encoding="utf-8"
        )
        self.session = Session(self.project)

    def write(self, rel: str, text: str) -> dict[str, Any]:
        """Agent zapíše celý soubor nástrojem Write (před akcí a po ní)."""
        tool_input = {"file_path": str(self.project / rel), "content": text}
        out = self.session.send("PreToolUse", tool_name="Write", tool_input=tool_input)
        if not denied(out):
            (self.project / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.project / rel).write_text(text, encoding="utf-8")
            self.session.send("PostToolUse", tool_name="Write", tool_input=tool_input)
        return out

    def test_new_file_over_limit_is_denied(self) -> None:
        """Zápis souboru nad limitem se zamítne, do limitu projde."""
        out = self.write("a.py", lines(6))
        self.assert_denied(out)
        self.assertIn("limit 5", str(out))
        self.assert_allowed(self.write("a.py", lines(5)))
        self.assertEqual(self.session.stop(), {})

    def test_excluded_and_other_files_pass(self) -> None:
        """Převzaté soubory (exclude) a soubory mimo paths limit nemají."""
        self.assert_allowed(self.write("vendor/lib.py", lines(50)))
        self.assert_allowed(self.write("data.txt", lines(50)))
        self.assertEqual(self.session.stop(), {})

    def test_shrinking_oversized_file_passes_but_blocks_stop(self) -> None:
        """Zmenšení nudle projde, ale práce neskončí, dokud limit nesplní."""
        (self.project / "big.py").write_text(lines(9), encoding="utf-8")
        self.assert_allowed(self.write("big.py", lines(8)))
        self.assertIn("big.py: 8 řádků, limit 5", str(self.session.stop()))
        self.assert_allowed(self.write("big.py", lines(4)))
        self.assertEqual(self.session.stop(), {})

    def test_growing_oversized_file_is_denied(self) -> None:
        """Nudle nesmí narůst ani zůstat stejně velká."""
        (self.project / "big.py").write_text(lines(9), encoding="utf-8")
        self.assert_denied(self.write("big.py", lines(9)))
        self.assert_denied(self.write("big.py", lines(10)))

    def test_edit_over_limit_gives_feedback(self) -> None:
        """Úprava, po které je soubor nad limitem, dostane zpětnou vazbu."""
        target = self.project / "e.py"
        target.write_text(lines(9), encoding="utf-8")
        tool_input = {"file_path": str(target), "old_string": "r0", "new_string": "q"}
        out = self.session.send("PostToolUse", tool_name="Edit", tool_input=tool_input)
        self.assertIn("e.py: 9 řádků, limit 5", str(out))

    def test_command_creating_big_file_is_caught(self) -> None:
        """Soubor nad limitem vytvořený příkazem: zpětná vazba a blokace konce."""
        _, post = self.session.bash("gen > g.py", effect=append(self.project / "g.py", lines(7)))
        self.assertIn("g.py: 7 řádků, limit 5", str(post))
        self.assertIn("g.py", str(self.session.stop()))

    def test_exceptions_only_by_user(self) -> None:
        """Soubor výjimek agent neupraví; výjimka zapsaná uživatelem limit zvýší."""
        self.assert_denied(self.write("vyjimky.txt", "big.py 9\n"))
        (self.project / "vyjimky.txt").write_text("big.py 9  # schválil uživatel\n", "utf-8")
        self.assert_allowed(self.write("big.py", lines(9)))
        self.assert_denied(self.write("big.py", lines(10)))
        self.assertEqual(self.session.stop(), {})

    def test_exceptions_changed_by_command_blocks_stop(self) -> None:
        """Změna souboru výjimek příkazem v shellu nepustí konec práce."""
        effect = append(self.project / "vyjimky.txt", "big.py 99\n")
        self.session.bash("echo big.py 99 >> vyjimky.txt", effect=effect)
        self.assertIn("upravuje jen uživatel", str(self.session.stop()))

    def test_max_lines_cli(self) -> None:
        """Kontrola pro pre-commit: soubor nad limitem vrátí kód 1."""
        (self.project / "ok.py").write_text(lines(5), encoding="utf-8")
        (self.project / "big.py").write_text(lines(6), encoding="utf-8")
        root = str(self.project)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(guard_max_lines.main([root, "ok.py"]), 0)
            self.assertEqual(guard_max_lines.main([root, "ok.py", "big.py"]), 1)
        self.assertIn("big.py: 6 řádků", err.getvalue())
