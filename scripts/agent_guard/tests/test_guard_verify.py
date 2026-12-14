"""Testy strážce skillů: Ověření před koncem práce a příkazy přes obal."""

from __future__ import annotations

from guard_case import GuardCase, Session, reason
from guard_fixtures import (
    SKILL_ISOLATE,
)
from guard_module import (
    guard_session,
)


class VerifyTest(GuardCase):
    """Ověření předepsané skillem před koncem práce."""

    def test_stop_requires_verification(self) -> None:
        """Konec práce po úpravě vyžaduje úspěšné ověření předepsané skillem."""
        session = Session(self.project)
        session.read("skills/edit-skill/SKILL.md")
        session.edit("conf/a.conf")
        out = session.stop()
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("check_conf.sh", out["reason"])
        session.bash("true check_conf.sh")
        self.assertFalse(session.stop())
        session.edit("conf/a.conf")
        self.assertEqual(session.stop().get("decision"), "block")

    def test_message_names_only_files_since_last_verification(self) -> None:
        """Hláška uvádí jen soubory upravené po posledním ověření, nejvýš tři a počet ostatních."""
        session = Session(self.project)
        session.read("skills/edit-skill/SKILL.md")
        session.edit("conf/old.conf")
        session.bash("true check_conf.sh")
        for name in ("a", "b", "c", "d", "e"):
            session.edit(f"conf/{name}.conf")
        text = session.stop()["reason"]
        self.assertNotIn("old.conf", text)
        self.assertIn("conf/a.conf, conf/b.conf, conf/c.conf a 2 dalších", text)

    def test_failed_verification_does_not_count(self) -> None:
        """Neúspěšný příkaz (PostToolUseFailure) se za ověření nepočítá."""
        session = Session(self.project)
        session.read("skills/edit-skill/SKILL.md")
        session.edit("conf/a.conf")
        common = {
            "tool_name": "Bash",
            "tool_input": {"command": "false check_conf.sh"},
            "tool_use_id": "f1",
        }
        session.send("PreToolUse", **common)
        session.send("PostToolUseFailure", **common)
        self.assertEqual(session.stop().get("decision"), "block")

    def test_verification_by_reading_screenshot(self) -> None:
        """Ověření typu `reads` splní přečtení odpovídajícího souboru."""
        session = Session(self.project)
        (self.project / "ui").mkdir()
        (self.project / "ui" / "i.html").write_text("x", encoding="utf-8")
        session.edit("ui/i.html")
        self.assertEqual(session.stop().get("decision"), "block")
        session.read("shots/a.png")
        self.assertFalse(session.stop())

    def test_stop_block_limit_tells_user(self) -> None:
        """Opakované zablokování konce má strop a pak se ohlásí uživateli."""
        session = Session(self.project)
        session.read("skills/edit-skill/SKILL.md")
        session.edit("conf/a.conf")
        for _ in range(guard_session.STOP_BLOCK_LIMIT):
            self.assertEqual(session.stop(active=True).get("decision"), "block")
        out = session.stop(active=True)
        self.assertNotIn("decision", out)
        self.assertIn("bez ověření", out["systemMessage"])


class IsolateTest(GuardCase):
    """Náročné příkazy jen přes obal (`isolate`)."""

    def test_isolate_requires_wrapper(self) -> None:
        """Náročný příkaz projde jen přes obal; zmínka v argumentu nevadí."""
        (self.project / "skills" / "isolate-skill").mkdir()
        (self.project / "skills" / "isolate-skill" / "SKILL.md").write_text(
            SKILL_ISOLATE, encoding="utf-8"
        )
        session = Session(self.project)
        pre, _ = session.bash("heavy big.svg", run=False)
        self.assert_denied(pre)
        self.assertIn("wrap.sh", reason(pre))
        pre, _ = session.bash("cd x && heavy big.svg", run=False)
        self.assert_denied(pre)
        pre, _ = session.bash("./wrap.sh -- heavy big.svg", run=False)
        self.assert_allowed(pre)
        pre, _ = session.bash("grep heavy notes.txt", run=False)
        self.assert_allowed(pre)
