"""Jádro strážce: události jedné session (před akcí, po akci, konec práce)."""

from __future__ import annotations

import os
import re
from pathlib import Path

from guard_agent_types import Decision
from guard_checks_activity import ActivityChecks
from guard_checks_ci import CiChecks
from guard_checks_foreign import ForeignChecks
from guard_checks_generated import GeneratedChecks
from guard_checks_secrets import check_printed
from guard_checks_verify import VerifyChecks
from guard_git import changed_files, rel_to_root, snapshot
from guard_heredoc import without_data_heredocs
from guard_orphans import orphan_report
from guard_outgoing import runs_push
from guard_paths import required_path, skill_md_name
from guard_rules import Skill
from guard_state import next_seq

STOP_BLOCK_LIMIT = 3
READ_VERBS = re.compile(r"\b(cat|sed|head|tail|less|bat|more)\b")
SKILL_PATH = re.compile(r"(?:^|[\s/'\"=])skills/([^/\s'\"]+)/SKILL\.md")


class Guard(ActivityChecks, ForeignChecks, CiChecks, VerifyChecks, GeneratedChecks):
    """Vyhodnocuje normalizované události jedné session."""

    # události před akcí ----------------------------------------------------

    def pre_edit(self, path: Path, new_text: str, result: str | None = None) -> Decision:
        """Úprava souboru nástrojem (Edit, Write…); `result` = obsah po úpravě, zná-li se."""
        decision = self.check_file_edit(path, result)
        if decision.action != "allow":
            return decision
        decision = self._require(
            self.skills_for_path(path, new_text), f"úprava {rel_to_root(path, self.root) or path}"
        )
        if decision.action == "allow":
            self.activity_begin(f"edit:{path}", path)
        return decision

    def pre_bash(self, command: str, cwd: Path, tool_use_id: str) -> Decision:
        """Příkaz v shellu: spouštěče příkazů a akce do cizích repozitářů."""
        self.state["snapshots"][tool_use_id] = snapshot(self.root)
        # Spouštěče se hledají v celém příkazu včetně heredoců: chyba v rozboru
        # shellu by tu znamenala obejití skillu, falešný poplach jen zdržení.
        matched = [s for s in self.skills if any(p.search(command) for p in s.commands)]
        decision = self._require(matched, f"příkaz `{command[:120]}`")
        if decision.action != "allow":
            return decision
        decision = self.check_isolate(command)
        if decision.action != "allow":
            return decision
        decision = check_printed(command, cwd)
        if decision.action != "allow":
            return decision
        decision = self.check_foreign(command, cwd)
        if decision.action == "allow":
            self.activity_begin(tool_use_id, command=command)
        return decision

    # události po akci ------------------------------------------------------

    def post_read(self, path: Path, ref: str = "") -> None:
        """Agent přečetl soubor; čtení s `ref` se započítá jen jednou."""
        if ref:
            seen: list[str] = self.state.setdefault("seen_reads", [])
            if ref in seen:
                return
            seen.append(ref)
            del seen[:-500]
        seq = next_seq(self.state)
        name = skill_md_name(path, self.root)
        if name and any(s.name == name for s in self.skills):
            self._reads()[name] = seq
        self._file_reads()[os.path.realpath(path)] = seq
        log = self.state["read_log"]
        log.append([path.as_posix(), seq])
        del log[:-200]

    def post_skill(self, name: str) -> None:
        """Agent úspěšně načetl skill nativním mechanismem (nástroj Skill)."""
        seq = next_seq(self.state)
        if any(s.name == name for s in self.skills):
            self._reads()[name] = seq

    def post_edit(self, path: Path) -> Decision:
        """Soubor byl upraven nástrojem; zpětná vazba, porušuje-li pravidla projektu."""
        self.activity_end(f"edit:{path}")
        self.state["edits"][path.as_posix()] = next_seq(self.state)
        self.state["stop_blocks"] = 0
        problems = self.file_problems([path])
        if problems:
            return Decision(
                "feedback", "Soubor porušuje pravidla projektu:\n" + "\n".join(problems)
            )
        return Decision()

    def post_bash(self, command: str, tool_use_id: str, cwd: Path | None = None) -> Decision:
        """Úspěšně doběhlý příkaz: čtení skillu, ověření, push, změněné soubory."""
        seq = next_seq(self.state)
        # Počítadlo zablokování konce nuluje jen příkaz, který něco změnil
        # (push, soubory v _changed_by_command). Čtení a dotazy na stav (gh run
        # list) ho nechají, jinak by agent, který jen ověřuje, že selhání
        # opravit nejde, strop nikdy nedosáhl.
        if runs_push(command):
            self.state["stop_blocks"] = 0
        self._note_command(command, seq)
        push_note = self.record_push(command, cwd or self.root)
        decision = self._changed_by_command(tool_use_id, seq, command)
        if push_note:
            reason = f"{decision.reason} {push_note}" if decision.reason else push_note
            return Decision("feedback", reason)
        return decision

    def _note_command(self, command: str, seq: int) -> None:
        """Zaznamená načtení skillů a povinných souborů a proběhlá ověření.

        Text heredoců, které shell nespustí, se nepočítá: zapsaný příkaz
        ověření ani zmínka o SKILL.md v obsahu souboru nic neověří ani nenačte.
        """
        command = without_data_heredocs(command)
        if READ_VERBS.search(command):
            for name in SKILL_PATH.findall(command):
                if any(s.name == name for s in self.skills):
                    self._reads()[name] = seq
            for skill in self.skills:
                for raw in skill.requires:
                    if raw in command:
                        self._file_reads()[required_path(raw, self.root)] = seq
        self.note_verify(command, seq)

    def _changed_by_command(self, tool_use_id: str, seq: int, command: str = "") -> Decision:
        """Soubory změněné příkazem; zpětná vazba při nenačteném skillu nebo délce."""
        since = self.activity_end(tool_use_id)
        before = self.state["snapshots"].pop(tool_use_id, None)
        if before is None:
            return Decision()
        after = snapshot(self.root)
        changed, note = self.own_changes(
            changed_files(before, after, self.root), after, since, command
        )
        if changed:
            self.state["stop_blocks"] = 0
        need: list[Skill] = []
        paths = [self.root / rel for rel in changed]
        for path in paths:
            self.state["edits"][path.as_posix()] = seq
            need += [s for s in self.skills_for_path(path) if not self.has_read(s)]
        reasons = [note] if note else []
        if need:
            reasons.append(
                self._require(need, f"příkaz změnil {', '.join(changed)}").reason
                + " Změna už proběhla: po načtení skillu ji zkontroluj a oprav."
            )
        problems = self.file_problems(paths)
        if problems:
            reasons.append("Příkaz změnil soubor proti pravidlům projektu:\n" + "\n".join(problems))
        return Decision("feedback", "\n".join(reasons)) if reasons else Decision()

    def compacted(self) -> Decision:
        """Zhuštění kontextu: načtené skilly už v kontextu nejsou."""
        self.state["reads"] = {}
        self.state["file_reads"] = {}
        return Decision(
            context=(
                "Kontext byl zhuštěn, obsah dříve načtených skillů v něm už není. "
                "Strážce (scripts/agent_guard) bude před akcemi vyžadovat jejich nové načtení."
            )
        )

    def stop(self, stop_hook_active: bool) -> Decision:
        """Konec práce: ověření, délka a druh souborů, CI pushnutých commitů a procesy testů."""
        ci, ci_note = self.ci_missing()
        missing = self.unverified() + self.file_problems() + ci + orphan_report()
        if not missing:
            self.state["stop_blocks"] = 0
            return Decision(user_message=ci_note)
        text = "\n".join(missing)
        if stop_hook_active and self.state["stop_blocks"] >= STOP_BLOCK_LIMIT:
            self.state["stop_blocks"] = 0
            self.state.get("pushes", {}).pop(self.agent, None)
            return Decision(
                user_message=(
                    "agent-guard: práce skončila bez ověření předepsaného skilly:\n" + text
                )
            )
        self.state["stop_blocks"] += 1
        return Decision(
            "block_stop",
            (
                "Po posledních úpravách chybí ověření předepsané skillem. Proveď ho, "
                "nebo uživateli výslovně napiš, proč ho provést nejde:\n" + text
            ),
        )
