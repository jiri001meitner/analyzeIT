"""Testy kontroly konfigurace ruff na společném základu (`guard_ruff_config`)."""

from __future__ import annotations

import importlib
import unittest

from guard_module import git, isolate_git_env, temp_dir

ruff_config = importlib.import_module("guard_ruff_config")

EXTEND = 'extend = "scripts/agent_guard/ruff_zaklad.toml"\n'


class RuffConfigTest(unittest.TestCase):
    """Projekt převezme základ a smí pravidla jen přidávat."""

    def setUp(self) -> None:
        isolate_git_env(self)
        self.root = temp_dir(self)
        git(self.root, "init", "-q")
        base = self.root / ruff_config.BASE
        base.parent.mkdir(parents=True)
        base.write_text("line-length = 100\n", encoding="utf-8")

    def gaps(self, name: str, text: str) -> list[str]:
        """Zapíše konfiguraci projektu a vrátí nedostatky."""
        (self.root / name).write_text(text, encoding="utf-8")
        gaps: list[str] = ruff_config.config_gaps(self.root)
        return gaps

    def test_missing_config(self) -> None:
        """Bez konfigurace se ohlásí, co přesně chybí."""
        gaps = ruff_config.config_gaps(self.root)
        self.assertEqual(len(gaps), 1)
        self.assertIn(ruff_config.BASE, gaps[0])

    def test_extend_and_extra_rules_pass(self) -> None:
        """Převzetí základu a přidaná pravidla projdou."""
        self.assertEqual(self.gaps("ruff.toml", EXTEND + '[lint]\nextend-select = ["PL"]\n'), [])

    def test_pyproject_section(self) -> None:
        """Konfigurace v pyproject.toml se čte ze sekce [tool.ruff]."""
        text = "[project]\nname = 'x'\n[tool.ruff]\n" + EXTEND
        self.assertEqual(self.gaps("pyproject.toml", text), [])

    def test_pyproject_without_ruff_is_missing(self) -> None:
        """pyproject.toml bez [tool.ruff] není konfigurace ruff."""
        gaps = self.gaps("pyproject.toml", "[project]\nname = 'x'\n")
        self.assertTrue(gaps and "konfigurace ruff" in gaps[0], gaps)

    def test_other_extend_rejected(self) -> None:
        """Jiný základ než společný se nepřijme."""
        gaps = self.gaps("ruff.toml", 'extend = "jiny.toml"\n')
        self.assertTrue(any("nepřebírá základ" in g for g in gaps), gaps)

    def test_weakening_keys_rejected(self) -> None:
        """Přepsání výběru, výjimky a vyloučení souborů se ohlásí."""
        text = EXTEND + 'line-length = 120\n[lint]\nselect = ["F"]\nignore = ["S101"]\n'
        gaps = self.gaps("ruff.toml", text)
        self.assertTrue(any("lint.ignore" in g and "lint.select" in g for g in gaps), gaps)
        self.assertTrue(any("line-length" in g for g in gaps), gaps)

    def test_reviving_base_ignore_rejected(self) -> None:
        """Výběr, který vrátí pravidlo vypnuté v základu (S → S603), se ohlásí."""
        base = self.root / ruff_config.BASE
        base.write_text('[lint]\nselect = ["S"]\nignore = ["S603"]\n', encoding="utf-8")
        for chosen in ('"S"', '"S6"', '"ALL"'):
            gaps = self.gaps("ruff.toml", EXTEND + f"[lint]\nextend-select = [{chosen}]\n")
            self.assertTrue(any("znovu zapíná" in g for g in gaps), (chosen, gaps))
        narrow = EXTEND + '[lint]\nextend-select = ["S7", "PL"]\n'
        self.assertEqual(self.gaps("ruff.toml", narrow), [])

    def test_invalid_toml(self) -> None:
        """Neplatný TOML je nedostatek, ne pád."""
        gaps = self.gaps("ruff.toml", "extend = \n")
        self.assertTrue(gaps and "nejde přečíst" in gaps[0], gaps)

    def test_nested_config_must_extend_base(self) -> None:
        """Vnořená konfigurace (aplikace v roli) převezme základ; cizí kód ne."""
        self.gaps("ruff.toml", EXTEND)
        app = self.root / "roles" / "app"
        foreign = self.root / "collections" / "ansible_collections" / "x"
        for directory in (app, foreign):
            directory.mkdir(parents=True)
            (directory / "pyproject.toml").write_text(
                '[tool.ruff.lint]\nselect = ["F"]\n', encoding="utf-8"
            )
        git(self.root, "add", "-A")
        gaps = ruff_config.config_gaps(self.root)
        self.assertTrue(any(g.startswith("roles/app/pyproject.toml nepřebírá") for g in gaps), gaps)
        self.assertTrue(any("roles/app/pyproject.toml oslabuje" in g for g in gaps), gaps)
        self.assertFalse(any("collections" in g for g in gaps), gaps)
        (app / "pyproject.toml").write_text(
            '[tool.ruff]\nextend = "../../scripts/agent_guard/ruff_zaklad.toml"\n', encoding="utf-8"
        )
        self.assertEqual(ruff_config.config_gaps(self.root), [])

    def test_dot_ruff_toml_checked_too(self) -> None:
        """Kořenový `.ruff.toml` (ruff ho bere přednostně) neunikne kontrole."""
        self.gaps("ruff.toml", EXTEND)
        gaps = self.gaps(".ruff.toml", EXTEND + '[lint]\nignore = ["S"]\n')
        self.assertTrue(any(g.startswith(".ruff.toml oslabuje") for g in gaps), gaps)

    def test_plugin_settings_and_target_rejected(self) -> None:
        """Nastavení pluginů, builtins a target-version oslabují; isort ne."""
        text = EXTEND + 'target-version = "py38"\nbuiltins = ["x"]\n'
        text += "[lint.flake8-bandit]\nhardcoded-tmp-directory = []\n"
        text += '[lint.isort]\nknown-first-party = ["a"]\n'
        joined = " ".join(self.gaps("ruff.toml", text))
        for key in ("target-version", "builtins", "lint.flake8-bandit"):
            self.assertIn(key, joined)
        self.assertNotIn("lint.isort", joined)

    def test_missing_base_file(self) -> None:
        """Chybí-li rozvezený základ, ohlásí se rozvoz."""
        (self.root / ruff_config.BASE).unlink()
        gaps = self.gaps("ruff.toml", EXTEND)
        self.assertTrue(any("rozvoz.py" in g for g in gaps), gaps)


if __name__ == "__main__":
    unittest.main()
