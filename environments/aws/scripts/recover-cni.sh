#!/usr/bin/env bash
# 역할: 초기 Cilium 설치 중단 복구
# 실행: WSL의 예외 복구 명령
# 입출력·영향: inventory → recover-cni.yml; API 정상·Cilium 미설치 조건에서만 적용
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
export ANSIBLE_CONFIG="$ROOT/.tools/kubespray/ansible.cfg"
export ANSIBLE_ROLES_PATH="$ROOT/.tools/kubespray/roles"
.venv/bin/ansible-playbook -i common/inventory/hosts.yml -i environments/aws/inventory/hosts.yml -i .local/aws/inventory/hosts.yaml environments/aws/bootstrap/recover-cni.yml --become > .local/aws/cni-recovery.log 2>&1 || { tail -n 65 .local/aws/cni-recovery.log; exit 1; }
tail -n 18 .local/aws/cni-recovery.log
