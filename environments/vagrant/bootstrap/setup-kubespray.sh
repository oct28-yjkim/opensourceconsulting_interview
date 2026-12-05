#!/usr/bin/env bash
# 역할: 고정 버전 Kubespray와 Python 준비
# 실행: bastion.sh가 Bastion의 vagrant 사용자로 호출
# 입출력·영향: lab.json의 tag·commit → 저장소·venv·inventory 생성; 클러스터 설치 전 단계
set -euo pipefail
cd /opt/interview
read -r TAG COMMIT < <(python3 -c 'import json; v=json.load(open("versions.json"));print(v["kubespray"],v["kubespray_commit"])')
if [ ! -d kubespray/.git ]; then
  git clone --depth 1 --branch "$TAG" https://github.com/kubernetes-sigs/kubespray.git kubespray
fi
test "$(git -C kubespray rev-parse HEAD)" = "$COMMIT" || { echo 'Kubespray commit differs; inspect the checkout.'; exit 1; }
python3 -m venv .venv
.venv/bin/pip install -r kubespray/requirements.txt -r requirements.txt
python3 render-inventory.py
echo 'Bastion ready. Use ./scripts/lab.sh vagrant cluster to install Kubernetes.'
