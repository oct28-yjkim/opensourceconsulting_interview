#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
test "$(git remote get-url origin)" = 'https://github.com/oct28-yjkim/opensourceconsulting_interview.git'
bash scripts/aws-snapshot.sh
git commit -m "${1:-Manage AWS platform through Argo CD}"
GIT_TERMINAL_PROMPT=0 git push origin HEAD:codex/aws-kubespray
