#!/usr/bin/env bash
# 역할: Bastion·노드의 실행 환경 준비
# 실행: WSL, Kubespray 설치 다음
# 입출력·영향: payload·bootstrap inventory → Ansible 준비·rsync·구형 코드 정리·클러스터 검사
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
.venv/bin/python scripts/aws-stage.py
export ANSIBLE_CONFIG="$ROOT/.tools/kubespray/ansible.cfg"
export ANSIBLE_ROLES_PATH="$ROOT/.tools/kubespray/roles"
.venv/bin/python -m compileall -q aws vagrant/payload
.venv/bin/ansible-playbook -i .local/bootstrap-hosts.yaml aws/bootstrap.yml --become > .local/runtime-bootstrap.log 2>&1 || { tail -n 50 .local/runtime-bootstrap.log; exit 1; }
rsync -az -e "ssh -F $ROOT/.local/ssh_config" .local/payload/ bastion:/opt/interview/
ssh -F .local/ssh_config bastion 'python3 /opt/interview/aws/cleanup-runtime.py'
ssh -F .local/ssh_config bastion 'bash /opt/interview/aws/bootstrap-user.sh' > .local/runtime-user.log 2>&1 || { tail -n 45 .local/runtime-user.log; exit 1; }
tail -n 8 .local/runtime-user.log
echo 'AWS runtime prepared; existing DB and authentication secrets have not been transferred by this script.'
