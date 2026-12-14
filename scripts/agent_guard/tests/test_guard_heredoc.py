"""Testy strážce skillů: text heredoců, který shell nespouští."""

from __future__ import annotations

import unittest

from guard_module import guard_heredoc

SSH = "cd x && FOO=1 /usr/bin/ssh h <<EOF\nmagick a b\nEOF"

CASES = (
    ("git commit -F - <<'EOF'\nfix\n\nconvert x\nEOF\nls", "git commit -F - <<'EOF'\nEOF\nls"),
    ("cat > f <<EOF\nmagick a b\nEOF", "cat > f <<EOF\nEOF"),
    ("cat <<-EOF\n\tmagick a b\n\tEOF\nls", "cat <<-EOF\n\tEOF\nls"),
    ("bash <<'EOF'\nmagick a b\nEOF", "bash <<'EOF'\nmagick a b\nEOF"),
    (SSH, SSH),
    ("grep -c x <<< 'magick'", "grep -c x <<< 'magick'"),
    ("cat <<EOF\nneukončený\nmagick", "cat <<EOF"),
)


class HeredocTest(unittest.TestCase):
    """Tělo heredocu se z příkazu odstraní, jen když ho shell nespustí."""

    def test_without_data_heredocs(self) -> None:
        """Data pro `cat`, `git` a podobné zmizí, skript pro `bash` a `ssh` zůstane."""
        for command, expected in CASES:
            with self.subTest(command=command):
                self.assertEqual(guard_heredoc.without_data_heredocs(command), expected)


if __name__ == "__main__":
    unittest.main()
