#!/usr/bin/env bash
# 역할: 검토할 공개 코드 index 구성
# 실행: WSL의 Git 작업 보조 명령
# 입출력·영향: 작업 트리 → git add 및 GitHub API용 내보내기; DB/VM 백업 명령 아님
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
git add -u
git add aws gitops/bootstrap gitops/platform gitops/aws vagrant/payload/platform/health.yaml
git diff --cached --check
.venv/bin/python scripts/aws-git-export.py
