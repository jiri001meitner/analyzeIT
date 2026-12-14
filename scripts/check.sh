#!/usr/bin/env bash
# Kontrola projektu analyzeIT (skill zakladani-repozitare v linuxadm):
# změněné soubory (s --all celý repozitář): shellcheck, ruff, pylint při .pylintrc
# a limit délky (scripts/agent_guard/guard_project_check.py, kopie z linuxadm).
#
#   scripts/check.sh          # změny proti HEAD
#   scripts/check.sh --all    # celý repozitář
set -Eeuo pipefail

main() {
  local root
  root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
  python3 "${root}/scripts/agent_guard/guard_project_check.py" "${root}" "$@"
}

main "$@"
