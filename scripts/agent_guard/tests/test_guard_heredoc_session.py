"""Testy strážce skillů: heredoc a spouštěče, ověření a načtení skillu."""

from __future__ import annotations

from guard_case import GuardCase, Session


class HeredocSessionTest(GuardCase):
    """Spouštěče platí i v heredocu; text heredocu nic neověří ani nenačte."""

    def test_trigger_anywhere_needs_skill(self) -> None:
        """Spouštěč skillu platí v celém příkazu, i v heredocu, který vypadá jako data.

        Rozbor shellu nepozná všechno (víceřádkové roury, `\\`, alias gitu,
        funkce `cat`), takže spouštěče se v textu heredocu nevynechávají.
        """
        session = Session(self.project)
        for command in (
            "cat > poznamka.md <<'EOF'\nPak spusť deploy-tool.\nEOF",
            "bash <<'EOF'\ndeploy-tool\nEOF",
            "python3 - <<'EOF'\nos.system('deploy-tool')\nEOF",
            "(\ncat <<'EOF'\ndeploy-tool\nEOF\n) | bash",
            "cat <<'EOF' \\\n| bash\ndeploy-tool\nEOF",
            "git -c alias.x='!sh' x <<'EOF'\ndeploy-tool\nEOF",
            "cat() { bash; }; cat <<'EOF'\ndeploy-tool\nEOF",
            "cat > /tmp/x.sh <<'EOF'\ndeploy-tool\nEOF\nbash /tmp/x.sh",
        ):
            with self.subTest(command=command):
                pre, _ = session.bash(command, run=False)
                self.assert_denied(pre)

    def test_verify_command_in_data_heredoc_does_not_verify(self) -> None:
        """Příkaz ověření zapsaný do souboru ověření nesplní, spuštěný přes bash ano."""
        session = Session(self.project)
        session.read("skills/edit-skill/SKILL.md")
        session.edit("conf/a.conf")
        session.bash("cat > navod.md <<'EOF'\nspusť check_conf.sh\nEOF")
        self.assertEqual(session.stop().get("decision"), "block")
        session.bash("bash <<'EOF'\ncheck_conf.sh\nEOF")
        self.assertFalse(session.stop())

    def test_skill_path_in_data_heredoc_is_not_a_read(self) -> None:
        """`cat skills/…/SKILL.md` v textu heredocu skill nenačte."""
        session = Session(self.project)
        session.bash("tee x.md <<'EOF'\ncat skills/edit-skill/SKILL.md\nEOF")
        pre, _ = session.bash("deploy-tool", run=False)
        self.assert_denied(pre)
        session.bash("cat skills/edit-skill/SKILL.md")
        pre, _ = session.bash("deploy-tool", run=False)
        self.assert_allowed(pre)
