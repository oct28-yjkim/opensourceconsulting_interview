#!/usr/bin/env bash
# 역할: Kubernetes 설치와 Bastion 접근 준비
# 실행: lab cluster → Bastion /opt/interview
# 입출력·영향: inventory·group_vars → Kubespray 적용·kubeconfig 설치; 앱 설치는 별도 bootstrap
set -euo pipefail
cd /opt/interview
export ANSIBLE_CONFIG=/opt/interview/kubespray/ansible.cfg
export ANSIBLE_HOST_KEY_CHECKING=True
# Override Kubespray defaults so verified host keys persist on the Bastion.
export ANSIBLE_SSH_ARGS="-o ControlMaster=auto -o ControlPersist=60s -o UserKnownHostsFile=/home/vagrant/.ssh/known_hosts"
export ANSIBLE_LOCAL_TEMP=/home/vagrant/.ansible/tmp
mkdir -p "$ANSIBLE_LOCAL_TEMP"
python3 render-inventory.py
.venv/bin/ansible -i inventory/common/hosts.yml -i inventory/environment/hosts.yml -i inventory/hosts.json k8s_cluster -m ping
# Optional Ansible arguments support a deliberate resume after a partial install.
.venv/bin/ansible-playbook -i inventory/common/hosts.yml -i inventory/environment/hosts.yml -i inventory/hosts.json kubespray/cluster.yml --become "$@"
install -d -m 700 /home/vagrant/.kube
install -d -m 755 /home/vagrant/.local/bin
install -m 600 inventory/artifacts/admin.conf /home/vagrant/.kube/config
install -m 755 inventory/artifacts/kubectl /home/vagrant/.local/bin/kubectl
/home/vagrant/.local/bin/kubectl wait --for=condition=Ready nodes --all --timeout=300s
echo 'Kubernetes ready. Next: ./scripts/lab.sh vagrant bootstrap'
