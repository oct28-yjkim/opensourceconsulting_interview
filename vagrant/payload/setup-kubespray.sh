#!/usr/bin/env bash
set -euo pipefail
cd /opt/interview
read -r TAG COMMIT < <(python3 -c 'import json; v=json.load(open("lab.json"));print(v["kubespray_tag"],v["kubespray_commit"])')
if [ ! -d kubespray/.git ]; then
  git clone --depth 1 --branch "$TAG" https://github.com/kubernetes-sigs/kubespray.git kubespray
fi
test "$(git -C kubespray rev-parse HEAD)" = "$COMMIT" || { echo 'Kubespray commit differs; inspect the checkout.'; exit 1; }
python3 -m venv .venv
.venv/bin/pip install -r kubespray/requirements.txt
python3 render-inventory.py
echo 'Bastion ready. Use lab.ps1 cluster to install Kubernetes.'
