#!/usr/bin/env bash
# 역할: Bastion만 부분 준비
# 실행: WSL의 보조 명령; inventory 생성 후
# 입출력·영향: payload·bootstrap.yml → Bastion 도구·소스; 전체 aws-runtime 대체용 아님
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
.venv/bin/python scripts/aws-stage.py
export ANSIBLE_CONFIG="$ROOT/.tools/kubespray/ansible.cfg"
.venv/bin/ansible-playbook -i .local/bootstrap-hosts.yaml aws/bootstrap.yml --limit bastion --become > .local/management-bootstrap.log 2>&1 || { tail -n 40 .local/management-bootstrap.log; exit 1; }
rsync -az -e "ssh -F $ROOT/.local/ssh_config" .local/payload/ bastion:/opt/interview/
ssh -F .local/ssh_config bastion 'bash /opt/interview/aws/bootstrap-user.sh prepare' > .local/management-user.log 2>&1 || { tail -n 35 .local/management-user.log; exit 1; }
echo 'Management host dependencies and runtime files prepared.'
