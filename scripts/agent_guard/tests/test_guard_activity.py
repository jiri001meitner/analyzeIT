"""Testy strážce: změny souborů se přičtou session, která je udělala (deník aktivity)."""

from __future__ import annotations

from typing import Any

from guard_case import GuardCase, Session


def bash_event(command: str, call_id: str) -> dict[str, Any]:
    """Pole události příkazu."""
    return {"tool_name": "Bash", "tool_input": {"command": command}, "tool_use_id": call_id}


class ActivityTest(GuardCase):
    """Souběžné sessions ve stejném stromu si změny nepřipisují navzájem."""

    def setUp(self) -> None:
        super().setUp()
        self.mine = Session(self.project, "mine")
        self.other = Session(self.project, "other")

    def write(self) -> None:
        """Změna souboru pod skillem (conf/a.conf)."""
        with (self.project / "conf" / "a.conf").open("a", encoding="utf-8") as handle:
            handle.write("z\n")

    def test_change_inside_long_command_belongs_to_short_one(self) -> None:
        """Krátký příkaz jiné session uvnitř dlouhého: změna patří krátkému."""
        self.mine.send("PreToolUse", **bash_event("./rozvoz.py", "m1"))
        self.other.send("PreToolUse", **bash_event("./kopiruj.sh", "o1"))
        self.write()
        out = self.other.send("PostToolUse", **bash_event("./kopiruj.sh", "o1"))
        self.assertIn("skills/edit-skill/SKILL.md", str(out.get("reason", "")))
        out = self.mine.send("PostToolUse", **bash_event("./rozvoz.py", "m1"))
        context = str(out.get("reason", ""))
        self.assertIn("jiná session (claude:other/main)", context)
        self.assertNotIn("SKILL.md", context)
        self.assertFalse(self.mine.stop())

    def test_command_naming_file_wins(self) -> None:
        """Příkaz, který soubor zmiňuje, má přednost před užším oknem."""
        self.mine.send("PreToolUse", **bash_event("sed -i s/x/y/ conf/a.conf", "m1"))
        self.other.send("PreToolUse", **bash_event("true", "o1"))
        self.write()
        out = self.other.send("PostToolUse", **bash_event("true", "o1"))
        self.assertIn("nepřičítají se ti", str(out.get("reason", "")))
        out = self.mine.send("PostToolUse", **bash_event("sed -i s/x/y/ conf/a.conf", "m1"))
        self.assertIn("SKILL.md", str(out.get("reason", "")))

    def test_edit_tool_claim_is_decisive(self) -> None:
        """Úprava nástrojem s cestou rozhodne i proti příkazu, který soubor zmiňuje."""
        self.other.read("skills/edit-skill/SKILL.md")
        self.mine.send("PreToolUse", **bash_event("cat conf/a.conf; sleep 1", "m1"))
        tool = {
            "tool_name": "Edit",
            "tool_input": {"file_path": str(self.project / "conf" / "a.conf")},
        }
        self.other.send("PreToolUse", **tool)
        self.write()
        self.other.send("PostToolUse", **tool)
        out = self.mine.send("PostToolUse", **bash_event("cat conf/a.conf; sleep 1", "m1"))
        self.assertIn("nepřičítají se ti", str(out.get("reason", "")))
        self.assertFalse(self.mine.stop())

    def test_alone_change_is_mine(self) -> None:
        """Bez souběžné session se změna přičte jako dřív."""
        self.mine.send("PreToolUse", **bash_event("./rozvoz.py", "m1"))
        self.write()
        out = self.mine.send("PostToolUse", **bash_event("./rozvoz.py", "m1"))
        self.assertIn("SKILL.md", str(out.get("reason", "")))

    def test_command_outside_project_gets_no_changes(self) -> None:
        """Příkaz celý mimo projekt: změna v projektu během něj mu nepatří."""
        command = f"cd {self.tmp / 'jinde'} && sleep 1"
        self.mine.send("PreToolUse", **bash_event(command, "m1"))
        self.write()
        out = self.mine.send("PostToolUse", **bash_event(command, "m1"))
        reason = str(out.get("reason", ""))
        self.assertIn("běžel jen mimo projekt", reason)
        self.assertNotIn("SKILL.md", reason)
        self.assertFalse(self.mine.stop())

    def test_command_outside_naming_project_is_mine(self) -> None:
        """Příkaz mimo projekt, který kořen projektu zmíní, změnu dostane."""
        command = f"cd {self.tmp / 'jinde'} && touch {self.project}/x"
        self.mine.send("PreToolUse", **bash_event(command, "m1"))
        self.write()
        out = self.mine.send("PostToolUse", **bash_event(command, "m1"))
        self.assertIn("SKILL.md", str(out.get("reason", "")))
