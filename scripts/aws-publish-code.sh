#!/usr/bin/env bash
# 역할: 코드 commit·push
# 실행: WSL의 Git 게시 보조 명령
# 입출력·영향: 검토한 변경 → snapshot·commit·origin push; 설치 절차에는 불필요
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
test "$(git remote get-url origin)" = 'https://github.com/oct28-yjkim/opensourceconsulting_interview.git'
bash scripts/aws-snapshot.sh
git commit -m "${1:-Manage AWS platform through Argo CD}"
GIT_TERMINAL_PROMPT=0 git push origin HEAD:codex/aws-kubespray
