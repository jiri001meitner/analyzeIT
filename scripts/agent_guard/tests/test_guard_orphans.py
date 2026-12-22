"""Testy hledání opuštěných procesů testů (guard_orphans.py)."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

from guard_module import load_module, temp_dir

orphans = load_module("guard_orphans", Path(__file__).resolve().parents[1] / "guard_orphans.py")
HZ = os.sysconf("SC_CLK_TCK")


class FindOrphansTest(unittest.TestCase):
    """Podstrčený /proc: kdo je opuštěný proces testu."""

    def setUp(self) -> None:
        self.proc = temp_dir(self)
        self.add(1, 0, "systemd", "/sbin/init", 0)
        self.add(50, 1, "systemd", "/usr/lib/systemd/systemd --user", 0)
        self.add(60, 50, "bash", "bash", 0)

    def add(self, pid: int, ppid: int, comm: str, cmd: str, start_s: int) -> None:
        """Podstrčený proces: comm, příkazová řádka a stat s rodičem a startem."""
        d = self.proc / str(pid)
        d.mkdir()
        (d / "comm").write_text(comm + "\n")
        (d / "cmdline").write_text(cmd.replace(" ", "\0") + "\0")
        rest = ["S", str(ppid)] + ["0"] * 17 + [str(start_s * HZ)]
        (d / "stat").write_text(f"{pid} ({comm}) " + " ".join(rest) + "\n")

    def found(self) -> list[int]:
        """Pid opuštěných procesů v podstrčeném /proc."""
        return [o.pid for o in orphans.find_orphans(self.proc, uptime_s=10_000, uid=os.getuid())]

    def test_lighthouse_chromium_bez_rodice(self) -> None:
        """Hlavní proces Chromia z Lighthouse bez rodiče; pomocné ne."""
        lighthouse = "/x/ms-playwright/chrome --headless=new --user-data-dir=/tmp/lighthouse.a"
        self.add(100, 50, "chrome", lighthouse, 100)
        self.add(101, 100, "chrome", "/x/ms-playwright/chrome --type=renderer --headless=new", 100)
        crashpad = "/x/ms-playwright/chrome_crashpad_handler --monitor-self"
        self.add(102, 50, "chrome_crashpad", crashpad, 100)
        self.assertEqual(self.found(), [100])

    def test_server_e2e_bez_rodice(self) -> None:
        """Testovací server, jehož rodič zanikl."""
        self.add(200, 1, "sh", "/bin/sh -c node e2e/server.ts 4325", 100)
        self.assertEqual(self.found(), [200])

    def test_bezici_test_s_rodicem_neni_opusteny(self) -> None:
        """Prohlížeč běžícího testu má rodiče."""
        self.add(300, 60, "chrome", "/x/ms-playwright/chrome --headless=new", 100)
        self.assertEqual(self.found(), [])

    def test_prohlizec_uzivatele_neni_test(self) -> None:
        """Prohlížeče uživatele s oknem se nehlásí."""
        self.add(400, 50, "firefox", "/usr/lib/firefox/firefox https://example.test", 100)
        self.add(401, 50, "chrome", "/opt/google/chrome/chrome --profile-directory=Default", 100)
        self.assertEqual(self.found(), [])

    def test_cerstve_odpojeny_se_jeste_nehlasi(self) -> None:
        """Proces mladší než MIN_AGE_S se nehlásí."""
        self.add(500, 50, "chrome", "/x/ms-playwright/chrome --headless=new", 10_000 - 30)
        self.assertEqual(self.found(), [])

    def test_hlaseni_obsahuje_pid_a_navod(self) -> None:
        """Hlášení uvádí pid a jak proces ukončit."""
        self.add(600, 50, "chrome", "/x/ms-playwright/chrome --headless=new", 100)
        found = orphans.find_orphans(self.proc, uptime_s=10_000, uid=os.getuid())
        with mock.patch.object(orphans, "find_orphans", return_value=found):
            text = orphans.orphan_report()[0]
        self.assertIn("pid 600", text)
        self.assertIn("kill", text)


if __name__ == "__main__":
    unittest.main()
