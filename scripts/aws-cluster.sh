#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
cp "$SOURCE"/scripts/aws-render.py scripts/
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
