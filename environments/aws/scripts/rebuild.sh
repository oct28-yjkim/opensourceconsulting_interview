#!/usr/bin/env bash
# 기존 실습 자원 전체 재생성: 백업 → 삭제 계획 → 명시적으로 승인한 저장 계획 적용.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
action="${1:-help}"
if (( $# )); then shift; fi
case "$action" in
  backup) exec python3 environments/aws/scripts/rebuild-backup.py "$@" ;;
  plan-destroy|apply-destroy) exec python3 environments/aws/scripts/rebuild-infrastructure.py "$action" "$@" ;;
  *) echo 'Usage: bash environments/aws/scripts/rebuild.sh {backup|plan-destroy --approved-rebuild|apply-destroy --approved-rebuild}' ;;
esac
