#!/usr/bin/env bash
# 역할: Bastion만 부분 준비
# 실행: WSL의 보조 명령; inventory 생성 후
# 입출력·영향: payload·bootstrap.yml → Bastion 도구·소스; 전체 aws-runtime 대체용 아님
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
.venv/bin/python scripts/stage.py aws
export ANSIBLE_CONFIG="$ROOT/.tools/kubespray/ansible.cfg"
.venv/bin/ansible-playbook -i common/inventory/hosts.yml -i environments/aws/inventory/hosts.yml -i .local/aws/bootstrap-hosts.yaml environments/aws/bootstrap/bootstrap.yml --limit bastion --become > .local/aws/management-bootstrap.log 2>&1 || { tail -n 40 .local/aws/management-bootstrap.log; exit 1; }
rsync -az -e "ssh -F $ROOT/.local/aws/ssh_config" .local/aws/payload/ bastion:/opt/interview/
ssh -F .local/aws/ssh_config bastion 'bash /opt/interview/aws/bootstrap-user.sh prepare' > .local/aws/management-user.log 2>&1 || { tail -n 35 .local/aws/management-user.log; exit 1; }
echo 'Management host dependencies and runtime files prepared.'
