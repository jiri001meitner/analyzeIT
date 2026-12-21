"""Testy strážce skillů: text heredoců, který shell nespouští."""

from __future__ import annotations

import unittest

from guard_module import guard_heredoc

SSH = "cd x && FOO=1 /usr/bin/ssh h <<EOF\nmagick a b\nEOF"
COMMIT = "git commit -F - <<'EOF'\nfix\n\nconvert x\nEOF\nls"
COMMIT_SUBST = "git commit -m \"$(cat <<'EOF'\nfix magick\nEOF\n)\" && ls"

# Tělo heredocu zmizí: příkaz ho jen čte jako data.
DATA = (
    (COMMIT, "git commit -F - <<'EOF'\nEOF\nls"),
    ("cat > f <<EOF\nmagick a b\nEOF", "cat > f <<EOF\nEOF"),
    ("cat <<-EOF\n\tmagick a b\n\tEOF\nls", "cat <<-EOF\n\tEOF\nls"),
    ("tee f <<'E-1'\nmagick\nE-1\nls", "tee f <<'E-1'\nE-1\nls"),
    (COMMIT_SUBST, "git commit -m \"$(cat <<'EOF'\nEOF\n)\" && ls"),
    ("cat <<EOF\nneukončený\nmagick", "cat <<EOF"),
    # Oddělovač je celé slovo: `EOF` heredoc `EOF-X` neukončí, zbytek jsou data.
    ("cat <<EOF-X\nmagick\nEOF\nmagick", "cat <<EOF-X"),
)

# Tělo heredocu zůstane: může se spustit, nebo `<<` není operátor heredocu.
KEPT = (
    "bash <<'EOF'\nmagick a b\nEOF",
    SSH,
    "grep -c x <<< 'magick'",
    "python3 - <<'EOF'\nos.system('magick')\nEOF",
    "perl - <<'EOF'\nsystem('magick')\nEOF",
    "cat <<'EOF' | bash\nmagick\nEOF",
    "sh -c \"$(cat <<'EOF'\nmagick\nEOF\n)\"",
    "source /dev/stdin <<'EOF'\nmagick\nEOF",
    "nohup bash <<'EOF'\nmagick\nEOF",
    "tee >(bash) <<'EOF'\nmagick\nEOF",
    "echo '<<EOF'\nmagick",
    "# viz <<EOF\nmagick",
    "echo $((1<<FOO))\nmagick",
    "x=`cat <<EOF`\nmagick\nEOF",
    "git commit -m \"$(\ncat <<'EOF'\nmagick\nEOF\n)\"",
)


class HeredocTest(unittest.TestCase):
    """Tělo heredocu se z příkazu odstraní, jen když ho shell prokazatelně nespustí."""

    def test_data_heredocs_are_removed(self) -> None:
        """Data pro `cat`, `tee`, `git` a text `$(cat <<EOF)` pro git zmizí."""
        for command, expected in DATA:
            with self.subTest(command=command):
                self.assertEqual(guard_heredoc.without_data_heredocs(command), expected)

    def test_executable_or_fake_heredocs_are_kept(self) -> None:
        """Interprety, roury, substituce a `<<` v uvozovkách či komentáři zůstanou."""
        for command in KEPT:
            with self.subTest(command=command):
                self.assertIn("magick", guard_heredoc.without_data_heredocs(command))


if __name__ == "__main__":
    unittest.main()
