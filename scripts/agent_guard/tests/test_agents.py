"""Testy adaptérů agentů (scripts/agent_guard/guard_agents.py).

Stejné scénáře se posílají ve formátu každého agenta (Claude Code, Codex,
Antigravity, Copilot CLI, lokální agenti orchestrátoru) a musí vést ke
stejnému rozhodnutí jádra. Tím se hlídá, že strážce funguje ve všech
agentech stejně a adaptéry se nerozjedou.
Formáty odpovídají událostem zachyceným z reálných běhů (README strážce).
"""

from __future__ import annotations

import json
import unittest

from guard_case import GuardCase
from guard_drivers import ClaudeDriver, CodexDriver, Driver
from guard_drivers_orchestrator import OrchestratorDriver
from guard_drivers_other import AntigravityDriver, CopilotDriver, guard_state
from guard_module import guard, guard_agent_codex, guard_agents, guard_session

DRIVERS: tuple[type[Driver], ...] = (
    ClaudeDriver,
    CodexDriver,
    AntigravityDriver,
    CopilotDriver,
    OrchestratorDriver,
)


class AgentParityTest(GuardCase):
    """Stejné scénáře ve všech agentech vedou ke stejnému výsledku."""

    def drivers(self) -> list[Driver]:
        """Ovladač každého agenta s vlastní session."""
        return [cls(self.project, self.tmp) for cls in DRIVERS]

    def test_every_adapter_has_driver(self) -> None:
        """Každý adaptér strážce je pokrytý testy shody."""
        self.assertEqual(set(guard_agents.ADAPTERS), {cls.agent for cls in DRIVERS})

    def test_edit_requires_skill(self) -> None:
        """Úprava pod skillem se zamítne, dokud agent skill nenačte."""
        for driver in self.drivers():
            with self.subTest(agent=driver.agent):
                self.assertTrue(driver.denied(driver.edit("conf/a.conf", "y")))
                driver.read("skills/edit-skill/SKILL.md")
                self.assertFalse(driver.denied(driver.edit("conf/a.conf", "y")))

    def test_command_trigger(self) -> None:
        """Příkaz, který spouští skill, se zamítne, dokud agent skill nenačte."""
        for driver in self.drivers():
            with self.subTest(agent=driver.agent):
                self.assertTrue(driver.denied(driver.pre_bash("deploy-tool run")))
                driver.read("skills/edit-skill/SKILL.md")
                self.assertFalse(driver.denied(driver.pre_bash("deploy-tool run")))

    def test_stop_requires_successful_verification(self) -> None:
        """Konec práce bez ověření se zablokuje; neúspěšné ověření se nepočítá."""
        for driver in self.drivers():
            with self.subTest(agent=driver.agent):
                driver.read("skills/edit-skill/SKILL.md")
                driver.edit("conf/a.conf", "y")
                self.assertTrue(driver.stop_blocked(driver.stop()))
                driver.bash("./check_conf.sh", ok=False)
                self.assertTrue(driver.stop_blocked(driver.stop(active=True)))
                driver.bash("./check_conf.sh")
                self.assertFalse(driver.stop_blocked(driver.stop(active=True)))

    def test_stop_block_limit(self) -> None:
        """Opakovaná blokace konce práce má ve všech agentech stejný strop."""
        for driver in self.drivers():
            with self.subTest(agent=driver.agent):
                driver.read("skills/edit-skill/SKILL.md")
                driver.edit("conf/a.conf", "y")
                self.assertTrue(driver.stop_blocked(driver.stop()))
                for _ in range(guard_session.STOP_BLOCK_LIMIT - 1):
                    self.assertTrue(driver.stop_blocked(driver.stop(active=True)))
                self.assertFalse(driver.stop_blocked(driver.stop(active=True)))

    def test_shell_edit_gives_feedback(self) -> None:
        """Úprava souboru shellem pod nenačteným skillem vrátí modelu zpětnou vazbu."""
        for driver in self.drivers():
            with self.subTest(agent=driver.agent):
                driver.step += 1
                command = "echo z >> conf/a.conf"
                driver.pre_bash(command)
                with (self.project / "conf" / "a.conf").open("a", encoding="utf-8") as handle:
                    handle.write("z\n")
                out = driver.post_bash(command, True)
                self.assertIn("skills/edit-skill/SKILL.md", driver.feedback(out))


class AdapterFormatTest(GuardCase):
    """Podrobnosti formátů, které testy shody nepokryjí."""

    def test_codex_patch_with_several_files(self) -> None:
        """apply_patch s více soubory: rozhoduje soubor pod skillem."""
        patch = (
            "*** Begin Patch\n*** Add File: notes.txt\n+a\n"
            "*** Update File: conf/a.conf\n@@\n-x\n+y\n*** End Patch"
        )
        self.assertEqual(
            guard_agent_codex.patch_files(patch), [("notes.txt", "a"), ("conf/a.conf", "y")]
        )
        payload = {
            "session_id": "c2",
            "hook_event_name": "PreToolUse",
            "cwd": str(self.project),
            "tool_name": "apply_patch",
            "tool_input": {"command": patch},
        }
        out = guard.run("codex", json.dumps(payload), self.project)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_codex_compaction(self) -> None:
        """SessionStart se zdrojem compact dá modelu kontext o zhuštění."""
        payload = {"session_id": "c3", "hook_event_name": "SessionStart", "source": "compact"}
        out = guard.run("codex", json.dumps(payload), self.project)
        self.assertIn("zhuštěn", out["hookSpecificOutput"]["additionalContext"])

    def test_codex_image_view_counts_as_read(self) -> None:
        """Obrázek z view_image (ImageView v transcriptu) splní ověření `reads`.

        Hook pro view_image Codex nevolá; otevření před úpravou se nepočítá
        ani při pozdějším hooku, kdy se transcript čte znovu.
        """
        driver = CodexDriver(self.project, self.tmp)
        (self.project / "ui").mkdir()
        (self.project / "ui" / "i.html").write_text("x", encoding="utf-8")

        def view(name: str) -> None:
            item = {"type": "ImageView", "id": name, "path": f"file:///tmp/shots/{name}.png"}
            record = {"type": "event_msg", "payload": {"type": "item_completed", "item": item}}
            with driver.transcript.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")

        view("before")
        driver.edit("ui/i.html", "y")
        self.assertTrue(driver.stop_blocked(driver.stop()))
        view("after")
        self.assertFalse(driver.stop_blocked(driver.stop()))

    def test_antigravity_allows_by_default(self) -> None:
        """PreToolUse i Stop v Antigravity vždy vrací povinné pole decision."""
        driver = AntigravityDriver(self.project, self.tmp)
        self.assertEqual(driver.pre_bash("ls"), {"decision": "allow"})
        self.assertEqual(driver.stop(), {"decision": "stop"})

    def test_antigravity_result_resolved_later(self) -> None:
        """Exit kód run_command se dořeší při dalším hooku, až je v transcriptu.

        Selhané ověření, po kterém agy rovnou skončí (Stop bez PreInvocation),
        konec práce nepustí.
        """
        driver = AntigravityDriver(self.project, self.tmp)
        driver.read("skills/edit-skill/SKILL.md")
        driver.edit("conf/a.conf", "y")
        driver.step += 1
        driver.pre_bash("./check_conf.sh")
        driver.tool("PostToolUse", "run_command", {"CommandLine": "./check_conf.sh"})
        self.assertEqual(len(guard_state(self.tmp)["pending"]), 1)
        driver.send(driver.base("PreInvocation"))
        self.assertEqual(len(guard_state(self.tmp)["pending"]), 1)
        result = {"step_index": driver.step, "content": "Command exited with code 2."}
        driver.transcript.write_text(json.dumps(result) + "\n", encoding="utf-8")
        self.assertTrue(driver.stop_blocked(driver.stop()))
        self.assertEqual(guard_state(self.tmp)["pending"], [])

    def test_internal_error_reaches_every_agent(self) -> None:
        """Rozbitý skill: akce projde a chybu uvidí uživatel nebo model.

        Copilot CLI nemá u preToolUse kanál pro zprávu, chybu tam jen propustí.
        """
        (self.project / "skills" / "edit-skill" / "SKILL.md").write_text(
            "---\nname: [\n---\n", encoding="utf-8"
        )
        for driver in [cls(self.project, self.tmp) for cls in DRIVERS]:
            with self.subTest(agent=driver.agent):
                out = driver.pre_bash("ls")
                self.assertFalse(driver.denied(out))
                if driver.agent != "copilot":
                    self.assertIn("agent-guard nefunguje", json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
