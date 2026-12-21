"""Testy strážce skillů: rozbor příkazu nesmí na dlouhém vstupu zamrznout.

Strážce rozebírá každý příkaz agenta. Vzory se zpětným vracením
(`git[^;]*?push`, `\\S*/`) byly na desítkách kB kvadratické, jeden
s vnořenými `$(…)` exponenciální (sekundy až minuty na příkaz).
"""

from __future__ import annotations

import time
import unittest

from guard_module import REPO, guard_command_position, guard_config, guard_heredoc, guard_outgoing

N = 8000
INPUTS = {
    "git": "git " * N,
    "ssh": "ssh\n" * N,
    "paren": "(" * (4 * N),
    "subst": "$(" * (2 * N),
    "quote": '"$(' * N,
    "options": "git " + "-x$(a)" * N,
    "heredocs": "cat " + "<<A " * 1000 + "\n" + "A\n" * 1000,
    "words": "cat " + "a " * (2 * N) + "<<EOF\nx\nEOF",
    "openssl": "openssl s_client " * 2000,
    "gh": "gh api " * 5000,
    "exec": " -exec" * 5000,
    "sudo": "sudo " * N,
    # Ze druhé oponentury: znaky začátku příkazu v přiřazení, cestě a prefixu.
    "assign": ";a=" * N,
    "paren-assign": "(a=" * N,
    "brace-path": "{a/" * N,
    "bang-path": "!a/" * N,
    "bang": "!" * N,
    "brace": "{" * N,
    "backslash": "\\" * N,
    "sudo-dash": "sudo-" * N,
    "env-dash": "x=1&env-" * N,
    "object": "a{b:c}" * N,
    "json": '{"a":' * N,
    "backtick": "git -C `" * N,
}
WRAPPER = guard_command_position.at_command_position(
    r"skills/izolovane-testy/scripts/izolovane\.sh"
)
# Na jeden vzor a vstup; skutečné časy jsou pod 0,03 s.
LIMIT = 0.5


class RegexSpeedTest(unittest.TestCase):
    """Spouštěče skillů repozitáře i rozbor strážce jsou rychlé i na zlém vstupu."""

    def test_skill_patterns(self) -> None:
        """Spouštěče `commands` a vzory `isolate` všech skillů."""
        skills = guard_config.load_skills(REPO)
        patterns = [(s.name, p) for s in skills for p in s.commands]
        patterns += [(s.name, p) for s in skills if s.isolate for p in s.isolate.commands]
        for name, text in INPUTS.items():
            for skill, pattern in patterns:
                started = time.monotonic()
                pattern.search(text)
                with self.subTest(input=name, skill=skill, pattern=pattern.pattern):
                    self.assertLess(time.monotonic() - started, LIMIT)

    def test_guard_parsing(self) -> None:
        """Heredocy, evidence pushe, odchozí akce gitu a obal `isolate`."""
        for name, text in INPUTS.items():
            started = time.monotonic()
            guard_heredoc.without_data_heredocs(text)
            guard_outgoing.runs_push(text)
            guard_outgoing.publishes(text)
            guard_outgoing.git_outgoing(text)
            WRAPPER.search(text)
            with self.subTest(input=name):
                self.assertLess(time.monotonic() - started, LIMIT)


if __name__ == "__main__":
    unittest.main()
