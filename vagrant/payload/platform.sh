#!/usr/bin/env bash
set -euo pipefail
cd /opt/interview
sudo bash /opt/interview/time-sync.sh
export ANSIBLE_SSH_ARGS="-o ControlMaster=auto -o ControlPersist=60s -o UserKnownHostsFile=/home/vagrant/.ssh/known_hosts"
.venv/bin/ansible -i inventory/hosts.json k8s_cluster --become \
  -m ansible.builtin.script -a /opt/interview/time-sync.sh
.venv/bin/python platform/install.py
exec .venv/bin/python platform/verify.py
