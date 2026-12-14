"""Testy strážce skillů: lhůta revize pravidel (`metadata.guard.revision`)."""

from __future__ import annotations

from datetime import date, timedelta

from guard_case import GuardCase, Session, reason

SKILL_REVISION = """---
name: rev-skill
description: Skill stojící na pravidlech s lhůtou revize.
metadata:
  guard:
    paths: ["web/*.html"]
    revision:
      file: "kb/pravidla.md"
      pattern: 'Revize nejpozději: (\\d{4}-\\d{2}-\\d{2})'
      message: "Postup: skills/revize/SKILL.md."
---

# Rev skill
"""


class RevisionTest(GuardCase):
    """Po uplynutí lhůty revize strážce akce pod skillem zamítne."""

    def setUp(self) -> None:
        super().setUp()
        (self.project / "kb").mkdir()
        (self.project / "web").mkdir()
        (self.project / "web" / "i.html").write_text("x", encoding="utf-8")
        (self.project / "skills" / "rev-skill").mkdir()
        (self.project / "skills" / "rev-skill" / "SKILL.md").write_text(
            SKILL_REVISION, encoding="utf-8"
        )

    def write_rules(self, text: str) -> None:
        """Soubor pravidel s daným obsahem."""
        (self.project / "kb" / "pravidla.md").write_text(text, encoding="utf-8")

    def edit(self) -> Session:
        """Session, která načetla skill (úpravu volá test)."""
        session = Session(self.project)
        session.skill("rev-skill")
        return session

    def test_future_deadline_passes(self) -> None:
        """Lhůta dnes nebo v budoucnu akci nebrání."""
        for days in (0, 30):
            with self.subTest(days=days):
                deadline = date.today() + timedelta(days=days)
                self.write_rules(f"Revize nejpozději: {deadline.isoformat()}\n")
                self.assert_allowed(self.edit().edit("web/i.html", post=False))

    def test_past_deadline_denies_with_procedure(self) -> None:
        """Po lhůtě se akce zamítne a důvod ukáže postup revize."""
        deadline = date.today() - timedelta(days=1)
        self.write_rules(f"Revize nejpozději: {deadline.isoformat()}\n")
        out = self.edit().edit("web/i.html", post=False)
        self.assert_denied(out)
        self.assertIn(f"uplynula {deadline.isoformat()}", reason(out))
        self.assertIn("skills/revize/SKILL.md", reason(out))

    def test_missing_or_invalid_date_denies(self) -> None:
        """Chybějící nebo neplatné datum se bere jako revize, která je na řadě."""
        cases = (("bez data\n", "chybí datum"), ("Revize nejpozději: 2026-13-40\n", "neplatné"))
        for text, expected in cases:
            with self.subTest(text=text):
                self.write_rules(text)
                out = self.edit().edit("web/i.html", post=False)
                self.assert_denied(out)
                self.assertIn(expected, reason(out))

    def test_unread_skill_reported_first(self) -> None:
        """Nenačtený skill se hlásí dřív než revize."""
        self.write_rules("Revize nejpozději: 2000-01-01\n")
        out = Session(self.project).edit("web/i.html", post=False)
        self.assert_denied(out)
        self.assertIn("skills/rev-skill/SKILL.md", reason(out))


SKILL_DVE_LHUTY = """---
name: rev2-skill
description: Skill se dvěma lhůtami.
metadata:
  guard:
    paths: ["web2/*.html"]
    revision:
      - file: "kb/pravidla.md"
        pattern: 'Revize nejpozději: (\\d{4}-\\d{2}-\\d{2})'
        message: "Úplná revize."
      - file: "kb/pravidla.md"
        pattern: 'Kontrola zdrojů nejpozději: (\\d{4}-\\d{2}-\\d{2})'
        message: "Kontrola zdrojů."
---

# Rev2 skill
"""


class RevisionListTest(GuardCase):
    """Seznam lhůt: platí každá zvlášť."""

    def test_each_deadline_checked(self) -> None:
        """Uplynulá kontrola zdrojů zastaví akci, i když úplná revize ještě neuplynula."""
        (self.project / "kb").mkdir()
        (self.project / "web2").mkdir()
        (self.project / "web2" / "i.html").write_text("x", encoding="utf-8")
        (self.project / "skills" / "rev2-skill").mkdir()
        (self.project / "skills" / "rev2-skill" / "SKILL.md").write_text(
            SKILL_DVE_LHUTY, encoding="utf-8"
        )
        budoucnost = (date.today() + timedelta(days=90)).isoformat()
        minulost = (date.today() - timedelta(days=1)).isoformat()
        pravidla = self.project / "kb" / "pravidla.md"
        for kontrola, ocekavano in ((budoucnost, None), (minulost, "Kontrola zdrojů.")):
            with self.subTest(kontrola=kontrola):
                pravidla.write_text(
                    f"Revize nejpozději: {budoucnost}\nKontrola zdrojů nejpozději: {kontrola}\n",
                    encoding="utf-8",
                )
                session = Session(self.project)
                session.skill("rev2-skill")
                out = session.edit("web2/i.html", post=False)
                if ocekavano is None:
                    self.assert_allowed(out)
                else:
                    self.assert_denied(out)
                    self.assertIn(ocekavano, reason(out))
                    self.assertNotIn("Úplná revize.", reason(out))
