#!/usr/bin/env bash
set -euo pipefail
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
cp "$SOURCE/aws/recover-cni.yml" aws/
export ANSIBLE_CONFIG="$ROOT/.tools/kubespray/ansible.cfg"
export ANSIBLE_ROLES_PATH="$ROOT/.tools/kubespray/roles"
.venv/bin/ansible-playbook -i inventory/aws/hosts.yaml aws/recover-cni.yml --become > .local/cni-recovery.log 2>&1 || { tail -n 65 .local/cni-recovery.log; exit 1; }
tail -n 18 .local/cni-recovery.log
