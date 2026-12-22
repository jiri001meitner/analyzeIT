"""Opuštěné procesy testů: prohlížeče a testovací servery bez rodiče.

Test, který skončí jinak než normálně (SIGKILL od časového limitu nebo
agenta), může nechat běžet prohlížeč nebo server: rodič zanikne a proces
převezme init nebo `systemd --user`. Takový proces už nikdo neukončí
(2026-12-21: dvě Chromia z Lighthouse po čtyři dny, 2,2 GB paměti, a server
e2e mordecAI po tři dny). Strážce je na konci práce vypíše a agent je ukončí.

Za test se bere jen proces, jehož příkaz to jednoznačně říká: prohlížeč bez
okna (Chromium s `--headless`, Firefox s `-headless`, WebKit Playwrightu,
prohlížeče z `ms-playwright`) a testovací servery (`e2e/server.ts`,
`astro preview`, `vite preview`). Prohlížeč a programy uživatele (s oknem)
mezi ně nepatří.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

PROC = Path("/proc")
# Pole `starttime` (22. pole) v /proc/<pid>/stat je po názvu procesu 20. (index 19).
STARTTIME = 19
# Proces mladší než tohle může být jen chvíli mezi rodiči (odpojení při startu).
MIN_AGE_S = 120
TEST_CMD = re.compile(
    r"(?:--headless\b|\s-headless\b|/ms-playwright/|\bpw_run\.sh\b"
    r"|\be2e/server\.ts\b|\bastro\s+preview\b|\bvite\s+preview\b)"
)
# Pomocné procesy Chromia (zygote, renderer) mají rodiče v hlavním procesu,
# crashpad se odpojí sám; hlásí se jen hlavní proces, ostatní skončí s ním.
CHROME_CHILD = re.compile(r"\s--type=|chrome_crashpad_handler")


@dataclass(frozen=True)
class Orphan:
    """Opuštěný proces testu."""

    pid: int
    age_s: int
    command: str


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _stat(proc: Path, pid: int) -> tuple[int, int] | None:
    """Rodič a čas startu (v tikách od startu systému) z /proc/<pid>/stat."""
    fields = _read(proc / str(pid) / "stat").rpartition(")")[2].split()
    if len(fields) <= STARTTIME:
        return None
    return int(fields[1]), int(fields[STARTTIME])


def _is_reaper(proc: Path, pid: int) -> bool:
    """Init nebo `systemd --user`: kdo přebírá procesy bez rodiče."""
    return pid == 1 or _read(proc / str(pid) / "comm").strip() == "systemd"


def find_orphans(
    proc: Path = PROC, uptime_s: float | None = None, uid: int | None = None
) -> list[Orphan]:
    """Opuštěné procesy testů uživatele `uid` (výchozí: aktuální)."""
    hz = os.sysconf("SC_CLK_TCK")
    uid = os.getuid() if uid is None else uid
    if uptime_s is None:
        uptime_s = float((_read(proc / "uptime").split() or ["0"])[0])
    found = []
    for entry in proc.iterdir():
        if not entry.name.isdigit() or not entry.is_dir():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
        except OSError:
            continue
        command = _read(entry / "cmdline").replace("\0", " ").strip()
        if not TEST_CMD.search(command) or CHROME_CHILD.search(command):
            continue
        info = _stat(proc, int(entry.name))
        if info is None or not _is_reaper(proc, info[0]):
            continue
        age = int(uptime_s - info[1] / hz)
        if age >= MIN_AGE_S:
            found.append(Orphan(int(entry.name), age, command[:160]))
    return sorted(found, key=lambda o: o.pid)


def orphan_report() -> list[str]:
    """Řádky pro konec práce: co ukončit (prázdné, když nic nevisí)."""
    orphans = find_orphans()
    if not orphans:
        return []
    lines = [
        (
            "Po testech zůstaly běžet opuštěné procesy (rodič zanikl, nikdo je "
            "neukončí). Ukonči je `kill <pid>` (nepomůže-li, `kill -KILL`) a zjisti, "
            "který test je nechal: ten oprav, aby po sobě uklidil i při přerušení:"
        )
    ]
    for o in orphans:
        age = f"{o.age_s // 3600} h {o.age_s % 3600 // 60} min"
        lines.append(f"  pid {o.pid}, běží {age}: {o.command}")
    return ["\n".join(lines)]
