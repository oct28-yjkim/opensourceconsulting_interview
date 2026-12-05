#!/usr/bin/env bash
set -euo pipefail
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
.venv/bin/python "$SOURCE/scripts/aws-stage.py"
export ANSIBLE_CONFIG="$ROOT/.tools/kubespray/ansible.cfg"
.venv/bin/ansible-playbook -i .local/bootstrap-hosts.yaml aws/bootstrap.yml --limit bastion --become > .local/management-bootstrap.log 2>&1 || { tail -n 40 .local/management-bootstrap.log; exit 1; }
rsync -az -e "ssh -F $ROOT/.local/ssh_config" .local/payload/ bastion:/opt/interview/
ssh -F .local/ssh_config bastion 'bash /opt/interview/aws/bootstrap-user.sh prepare' > .local/management-user.log 2>&1 || { tail -n 35 .local/management-user.log; exit 1; }
echo 'Management host dependencies and runtime files prepared.'
