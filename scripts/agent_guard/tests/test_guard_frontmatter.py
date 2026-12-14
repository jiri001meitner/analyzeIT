"""Testy strážce skillů: Frontmatter skillů."""

from __future__ import annotations

import unittest

from guard_module import (
    guard_config,
    guard_frontmatter,
    guard_rules,
)


class FrontmatterTest(unittest.TestCase):
    """Chyby konfigurace ve frontmatteru."""

    def test_top_level_guard_is_rejected(self) -> None:
        """Blok guard na nejvyšší úrovni frontmatteru je chyba (patří pod metadata)."""
        text = "---\nname: x\ndescription: x\nguard: {}\n---\n"
        with self.assertRaisesRegex(guard_rules.GuardConfigError, "patří pod metadata"):
            guard_frontmatter.parse_frontmatter(text, "x")

    def test_invalid_yaml_frontmatter_is_rejected(self) -> None:
        """Frontmatter musí být platný YAML (popis s `: ` v uvozovkách)."""
        text = "---\nname: x\ndescription: a: b\nmetadata:\n  guard: {}\n---\n"
        with self.assertRaisesRegex(guard_rules.GuardConfigError, "platný YAML"):
            guard_frontmatter.parse_frontmatter(text, "x")

    def test_isolate_needs_commands_and_wrapper(self) -> None:
        """Neúplné pravidlo isolate je chyba konfigurace."""
        with self.assertRaises(guard_rules.GuardConfigError):
            guard_config.skill_from_frontmatter(
                "x", {"guard": {"isolate": {"commands": ["a"]}}}, "x"
            )


if __name__ == "__main__":
    unittest.main()
