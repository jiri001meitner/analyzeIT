"""Testy limitu délky podle skutečného skillu `modularita`: jen program, ne dokumenty."""

from __future__ import annotations

import contextlib
import importlib
import io
import shutil
from pathlib import Path

from guard_case import GuardCase

guard_max_lines = importlib.import_module("guard_max_lines")
MODULARITA = Path(__file__).resolve().parents[3] / "skills" / "modularita" / "SKILL.md"


class TypstScopeTest(GuardCase):
    """Šablona Typstu je program s limitem, dokument v Typstu ne."""

    def setUp(self) -> None:
        super().setUp()
        (self.project / "skills" / "modularita").mkdir()
        shutil.copy(MODULARITA, self.project / "skills" / "modularita" / "SKILL.md")

    def check(self, rel: str) -> int:
        """Kontrola pre-commitu nad jedním souborem s 300 řádky."""
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"r{i}\n" for i in range(300)), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            code: int = guard_max_lines.main([str(self.project), rel])
        return code

    def test_template_counts(self) -> None:
        """Šablona a její modul v templates/ limit mají."""
        self.assertEqual(self.check("typst_to_pdf/templates/contract.typ"), 1)
        self.assertEqual(self.check("src/lib/pdf/templates/document.typ"), 1)

    def test_document_does_not_count(self) -> None:
        """Smlouva nebo dopis v Typstu limit nemá."""
        self.assertEqual(self.check("pripady/smlouvy/2026_x/smlouva.typ"), 0)
        self.assertEqual(self.check("people/Jiri/2026/dopis.typ"), 0)

    def test_html_does_not_count(self) -> None:
        """Soubor HTML (stažený dokument) limit nemá, šablona HTML ano."""
        self.assertEqual(self.check("pripady/smlouvy/2026_x/sazebnik.html"), 0)
        self.assertEqual(self.check("templates/private/index.html.j2"), 1)

    def test_program_still_counts(self) -> None:
        """Ostatní jazyky se počítají dál."""
        self.assertEqual(self.check("scripts/nastroj.py"), 1)
