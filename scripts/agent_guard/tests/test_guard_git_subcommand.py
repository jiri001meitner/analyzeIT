"""Testy strážce skillů: rozpoznání podpříkazů gitu push a commit."""

from __future__ import annotations

import time
import unittest

from guard_module import guard_outgoing

PUSH = (
    "git push origin main",
    "cd x && git push",
    "git\tpush",
    "git -C /x push",
    'git -C "$d" push origin main',
    "git -c 'credential.helper=!gh auth git-credential' push origin b",
    "git --git-dir=/a/.git push",
    "git --work-tree /w push",
    "git --no-pager push",
    '"git" push',
    "'git' push",
    'git -C $(dirname "$f") push',
    "git -C x/$(echo y) push",
    "git -C a\\ b push",
    "git \\\npush",
    "git -C a -c b=c push",
    "git $GITOPTS push",
    "git ${O} push",
    'git -C "$(dirname "$(readlink -f "$(command -v x)")")" push',
    "/usr/bin/git push",
    "git -C x # komentář\ngit push",
    "echo `git push`",
    "x=`git push`",
    "bash -c 'git push'",
    'sh -c "git -C /r push"',
    "watch -n1 'git push'",
    "\\git push",
    "git 2>/dev/null push",
    "git > /dev/null push",
    "git 2>&1 push",
    'echo "x git -C a" ; git push',
    'git "push"',
    "git -C `pwd` push",
    "git --work-tree=`pwd` push",
    "git -c user.name=`whoami` push",
    "git -C x`y` push",
    "a=`git -C x push`",
)
NOT_PUSH = (
    "git stash push -q f",
    "git log --grep push",
    'git commit -m "then push"',
    "echo git is not push",
    "git status # push",
    "git status; echo push",
    "git-lfs push",
    "cat .git push",
)


class GitSubcommandTest(unittest.TestCase):
    """`push` a `commit` se počítají jen jako podpříkaz gitu."""

    def test_push(self) -> None:
        """Push i s globálními přepínači; slovo push jinde za `git` ne."""
        for command in PUSH:
            with self.subTest(command=command):
                self.assertTrue(guard_outgoing.runs_push(command))
        for command in NOT_PUSH:
            with self.subTest(command=command):
                self.assertFalse(guard_outgoing.runs_push(command))

    def test_linear_time(self) -> None:
        """Dlouhý příkaz se rozebere hned (regulární výraz se tu vracel sekundy)."""
        started = time.monotonic()
        for command in (
            "git " + "-x$(a)" * 2000 + " status",
            "git -C " + "$((" * 2000,
            # Hluboké vnoření nesmí shodit strážce (dřív RecursionError).
            "git -C " + '$("' * 2000,
            '"$(' * 2000 + ')"' * 2000,
        ):
            self.assertFalse(guard_outgoing.runs_push(command))
        # Mnoho volání gitu: rozbor se omezí a push se předpokládá.
        for command in ("git " + "-C git " * 4000, "git -C " + "$(git -C " * 4000):
            self.assertTrue(guard_outgoing.runs_push(command))
        self.assertLess(time.monotonic() - started, 1.0)

    def test_outgoing_stays_loose(self) -> None:
        """Kontrola cizích repozitářů bere slovo kdekoli za `git`: raději poplach než propuštění."""
        for command in (*PUSH, "git stash push"):
            with self.subTest(command=command):
                self.assertTrue(guard_outgoing.publishes(command))
                self.assertTrue(guard_outgoing.git_outgoing(command))
        self.assertTrue(guard_outgoing.git_outgoing("git -C r commit --amend"))

    def test_runs_push_ignores_data_heredoc(self) -> None:
        """Push v textu heredocu není push, ve skriptu pro bash ano."""
        self.assertFalse(guard_outgoing.runs_push("cat > f <<'EOF'\ngit push\nEOF"))
        self.assertTrue(guard_outgoing.runs_push("bash <<'EOF'\ngit push\nEOF"))


if __name__ == "__main__":
    unittest.main()
