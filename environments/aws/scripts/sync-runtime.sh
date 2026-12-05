#!/usr/bin/env bash
# 역할: 기존 Bastion 실행 코드 갱신
# 실행: AWS 체크아웃의 WSL
# 입출력·영향: .local/aws/payload → rsync·구형 코드 정리; bootstrap과 Git push는 별도
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
.venv/bin/python scripts/stage.py aws
rsync -az -e "ssh -F $ROOT/.local/aws/ssh_config" .local/aws/payload/ bastion:/opt/interview/
ssh -F .local/aws/ssh_config bastion 'python3 /opt/interview/aws/cleanup-runtime.py'
echo 'AWS runtime source synchronized; existing credential state retained.'
