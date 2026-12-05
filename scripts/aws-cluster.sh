#!/usr/bin/env bash
# 역할: EC2에 Kubernetes·Cilium 설치
# 실행: AWS 체크아웃의 WSL
# 입출력·영향: 생성한 inventory → Bastion 경유 Kubespray cluster.yml 적용
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if ! grep -q '^\*\.tfvars\.json$' .gitignore; then printf '\n*.tfvars.json\n' >> .gitignore; fi
.venv/bin/python scripts/aws-render.py
export ANSIBLE_CONFIG="$ROOT/.tools/kubespray/ansible.cfg"
export ANSIBLE_ROLES_PATH="$ROOT/.tools/kubespray/roles"
export ANSIBLE_LOG_PATH="$ROOT/.local/kubespray-ansible.log"
for attempt in $(seq 1 40); do
  if ssh -F .local/ssh_config bastion 'cloud-init status --wait >/dev/null' 2>/dev/null; then break; fi
  sleep 5
done
.venv/bin/ansible -i inventory/aws/hosts.yaml all -m ping
echo 'Installing Kubernetes using the full Kubespray playbook.'
.venv/bin/ansible-playbook -i inventory/aws/hosts.yaml .tools/kubespray/cluster.yml --become > .local/cluster-install.log 2>&1 || { tail -n 65 .local/cluster-install.log; exit 1; }
tail -n 18 .local/cluster-install.log
echo 'Kubespray cluster installation finished.'
