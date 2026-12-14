"""Testy kontroly verzí (scripts/agent_guard/versions.py).

Zdroje verzí (`gh`, `python3 -m pip`) jsou podvržené skripty v PATH, testy
nepotřebují síť. Soubor je shodný ve všech repozitářích se strážcem.
"""

from __future__ import annotations

import contextlib
import io
import os
import unittest
from pathlib import Path

from guard_module import load_module, set_env, temp_dir

versions = load_module("versions", Path(__file__).resolve().parents[1] / "versions.py")

FAKE_GH = """#!/bin/sh
# Podvržené gh: tag nejnovějšího vydání podle názvu akce.
case "$2" in
  repos/actions/checkout/releases/latest) echo v7.0.1 ;;
  repos/actions/setup-python/releases/latest) echo v7.1.0 ;;
  repos/actions/checkout/commits/v7.0.1) echo aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ;;
  *) echo "HTTP 404" >&2; exit 1 ;;
esac
"""

FAKE_PYTHON = """#!/bin/sh
# Podvržené python3 -m pip index versions <balík>.
for last; do :; done
case "$last" in
  ruff) echo "ruff (0.17.6)" ;;
  PyYAML|pyyaml) echo "PyYAML (6.0.4)" ;;
  *) echo "ERROR: No matching distribution found" >&2; exit 1 ;;
esac
"""

WORKFLOW = """name: CI
jobs:
  ci:
    steps:
      - uses: actions/checkout@{checkout}
      - uses: actions/setup-python@v7
      - uses: actions/checkout@{sha}
"""


class VersionsTest(unittest.TestCase):
    """Porovnání verzí v souborech s nejnovějšími vydáními."""

    def setUp(self) -> None:
        self.tmp = temp_dir(self)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for name, text in (("gh", FAKE_GH), ("python3", FAKE_PYTHON)):
            (bin_dir / name).write_text(text, encoding="utf-8")
            (bin_dir / name).chmod(0o755)
        set_env(self, PATH=f"{bin_dir}:{os.environ['PATH']}")
        self.root = self.tmp / "proj"
        (self.root / ".github" / "workflows").mkdir(parents=True)
        self.workflow = self.root / ".github" / "workflows" / "ci.yml"
        self.requirements = self.root / "requirements-dev.txt"

    def write(self, checkout: str = "v7", pins: str = "ruff==0.17.6\nPyYAML==6.0.4\n") -> None:
        """Workflow a requirements s danými verzemi."""
        self.workflow.write_text(
            WORKFLOW.replace("{checkout}", checkout).replace("{sha}", "a" * 40), encoding="utf-8"
        )
        self.requirements.write_text(f"# nástroje\n{pins}", encoding="utf-8")

    def check(self) -> tuple[int, str]:
        """Spustí kontrolu v kořeni projektu a vrátí kód a výstup."""
        out = io.StringIO()
        with (
            contextlib.chdir(self.root),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            code = versions.main([])
        return code, out.getvalue()

    def test_current_versions_pass(self) -> None:
        """Plovoucí hlavní verze, přesné verze i SHA nejnovějšího vydání projdou."""
        self.write()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("2 souborů, vše v nejnovější verzi", out)

    def test_outdated_action_fails(self) -> None:
        """Starší hlavní verze akce je chyba."""
        self.write(checkout="v4")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("actions/checkout v4 je zastaralá, nejnovější je v7.0.1", out)

    def test_outdated_pin_fails(self) -> None:
        """Starší pevná verze balíku je chyba."""
        self.write(pins="ruff==0.17.5\n")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("ruff 0.17.5 je zastaralá, nejnovější je 0.17.6", out)

    def test_outdated_sha_fails(self) -> None:
        """SHA, které není commitem nejnovějšího vydání, je chyba."""
        self.write()
        self.workflow.write_text(
            self.workflow.read_text(encoding="utf-8").replace("a" * 40, "b" * 40), encoding="utf-8"
        )
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn(f"actions/checkout {'b' * 40} je zastaralá", out)

    def test_unknown_source_fails(self) -> None:
        """Verzi, kterou nejde ověřit, kontrola nepustí."""
        self.write(pins="neexistuje==1.0\n")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("neexistuje 1.0: nejnovější verzi nejde zjistit", out)

    def test_venv_is_skipped(self) -> None:
        """requirements ve virtuálním prostředí se nekontrolují."""
        self.write()
        (self.root / ".venv").mkdir()
        (self.root / ".venv" / "requirements.txt").write_text("ruff==0.1\n", encoding="utf-8")
        self.assertEqual(self.check()[0], 0)

    def test_is_current(self) -> None:
        """Porovnání verzí: plovoucí hlavní, přesná, starší."""
        self.assertTrue(versions.is_current("v7", "v7.0.1"))
        self.assertTrue(versions.is_current("6.0.4", "6.0.4"))
        self.assertFalse(versions.is_current("v5", "v7.1.0"))
        self.assertFalse(versions.is_current("6.0.3", "6.0.4"))
        self.assertFalse(versions.is_current("main", "v7.0.1"))


if __name__ == "__main__":
    unittest.main()
