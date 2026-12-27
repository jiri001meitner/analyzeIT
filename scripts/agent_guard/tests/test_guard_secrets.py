"""Testy strážce skillů: tajemství natvrdo se nevypíše a neprojde do commitu."""

from __future__ import annotations

import contextlib
import importlib
import io
import json

from guard_case import GuardCase, Session, reason

guard_max_lines = importlib.import_module("guard_max_lines")
guard_secrets = importlib.import_module("guard_secrets")

# Vymyšlená hodnota, složená, aby ji nehlásily skenery repozitáře.
FAKE = "x7Kq2" + "Vb9Tz4Lm8Rw3Np6"
SCRIPT = f"#!/bin/bash\nMOJE_CLIENT_SECRET='{FAKE}'\necho ahoj\n"


class DetectionTest(GuardCase):
    """Co je a co není tajemství."""

    def test_found(self) -> None:
        """Přiřazení v shellu, YAML, JSON a kódu a klíč známého tvaru."""
        for text in (
            SCRIPT,
            f"export API_KEY={FAKE}",
            f"  token: {FAKE}",
            f'  "password": "{FAKE}",',
            f'const apiKey = "{FAKE}";',
            "url = " + "gh" + "p_" + "a1" * 18,
        ):
            self.assertEqual(len(guard_secrets.find_secrets(text)), 1, text)

    def test_not_found(self) -> None:
        """Odkaz na hodnotu, šablona a slovo bez číslic."""
        for text in (
            'TOKEN="$(cat soubor)"',
            "password: {{ vault.heslo_uzivatele_1 }}",
            'token = "vychozi-hodnota-bez-cisel"',
            "TokenV2:  r.ObjectToken.V2.Token,",
            "PASSWORD=heslo1",
            f"HMAC_SECRET_FILE=/run/secrets/{FAKE}",
        ):
            self.assertEqual(guard_secrets.find_secrets(text), [], text)

    def test_weak_password_in_env(self) -> None:
        """V .env je tajemstvím i slabé heslo."""
        self.assertEqual(len(guard_secrets.find_secrets("PASSWORD=heslo1", env=True)), 1)


class SecretFileTest(GuardCase):
    """Čtení, úprava a commit souboru s tajemstvím."""

    def setUp(self) -> None:
        super().setUp()
        # Cesta dočasného projektu nesmí vypadat jako testovací data (SAMPLE).
        (self.project / "tajne.sh").write_text(SCRIPT, encoding="utf-8")
        (self.project / "ciste.sh").write_text("echo ahoj\n", encoding="utf-8")
        (self.project / ".gitignore").write_text(".env\n", encoding="utf-8")
        (self.project / ".env").write_text("DB_PASSWORD=slabe1\n", encoding="utf-8")
        self.session = Session(self.project)

    def test_printing_denied_without_value(self) -> None:
        """Vypisující příkazy se zamítnou a hlášení hodnotu neobsahuje."""
        for command in (
            "cat tajne.sh",
            "head -12 ./tajne.sh",
            "ls && sed -n 1,3p tajne.sh | head",
            "grep -n echo *.sh",
            "cat ciste.sh tajne.sh",
            "cat .env",
            f"cd /tmp; cat {self.project}/tajne.sh",
        ):
            out = self.session.bash(command, run=False)[0]
            self.assert_denied(out)
            self.assertNotIn(FAKE, json.dumps(out))
        denial = self.session.bash("cat tajne.sh", run=False)[0]
        self.assertIn("řádek 2 (MOJE_CLIENT_SECRET)", reason(denial))

    def test_silent_allowed(self) -> None:
        """Filtr, počet, výstup do souboru, úprava na místě a čistý soubor projdou."""
        for command in (
            "cat tajne.sh | skills/cteni-logu-bez-tajemstvi/scripts/bezpecny_log.sh",
            "grep -c SECRET tajne.sh",
            "wc -l tajne.sh",
            "cat tajne.sh > kopie",
            "sed -i s/ahoj/nazdar/ tajne.sh",
            "cat ciste.sh",
            "cat neexistuje.sh",
            "bash tajne.sh",
        ):
            self.assert_allowed(self.session.bash(command, run=False)[0])

    def test_read_tool(self) -> None:
        """Nástroj Read soubor s tajemstvím nepřečte, čistý ano."""
        for name, expected in (("tajne.sh", self.assert_denied), ("ciste.sh", self.assert_allowed)):
            tool_input = {"file_path": str(self.project / name)}
            expected(self.session.send("PreToolUse", tool_name="Read", tool_input=tool_input))

    def test_edit_blocks_stop(self) -> None:
        """Upravený soubor s tajemstvím nepustí konec práce, ignorovaný .env ano."""
        self.session.edit(".env")
        self.assertNotIn("tajemství natvrdo", json.dumps(self.session.stop(), ensure_ascii=False))
        self.session.edit("tajne.sh")
        out = json.dumps(self.session.stop(), ensure_ascii=False)
        self.assertIn("tajne.sh: tajemství natvrdo", out)
        self.assertNotIn(FAKE, out)

    def test_precommit(self) -> None:
        """Kontrola pro pre-commit soubor s tajemstvím nepustí."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(guard_max_lines.main([str(self.project), "tajne.sh"]), 1)
            self.assertEqual(guard_max_lines.main([str(self.project), "ciste.sh"]), 0)
        self.assertNotIn(FAKE, err.getvalue())
