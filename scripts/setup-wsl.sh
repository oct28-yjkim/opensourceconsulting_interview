#!/usr/bin/env bash
# 역할: 고정 버전 로컬 도구 설치
# 실행: aws-prepare.sh → WSL x86_64
# 입출력·영향: versions.json·requirements → .tools·.venv 생성; 다운로드 해시 확인
# Run from the SINGLE WSL-native checkout used for Terraform state.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
case "$ROOT" in /mnt/*) echo 'Copy/clone into ~/work/interview-infra before running.'; exit 1;; esac
command -v curl >/dev/null
command -v unzip >/dev/null
command -v git >/dev/null
python3 -m venv .venv
mkdir -p .tools/bin .cache/downloads
read -r TF HELM KUBE KSPRAY < <(python3 -c 'import json;v=json.load(open("versions.json"));print(v["terraform"],v["helm"],v["kubernetes"],v["kubespray"])')
cd .cache/downloads
curl --fail --location --output terraform.zip "https://releases.hashicorp.com/terraform/$TF/terraform_${TF}_linux_amd64.zip"
curl --fail --location --output terraform.sha256 "https://releases.hashicorp.com/terraform/$TF/terraform_${TF}_SHA256SUMS"
EXPECTED="$(awk -v name="terraform_${TF}_linux_amd64.zip" '$2 == name {print $1}' terraform.sha256)"
printf '%s  terraform.zip\n' "$EXPECTED" | sha256sum --check --status
unzip -o terraform.zip terraform -d "$ROOT/.tools/bin"
curl --fail --location --output helm.tar.gz "https://get.helm.sh/helm-${HELM}-linux-amd64.tar.gz"
curl --fail --location --output helm.sha256 "https://get.helm.sh/helm-${HELM}-linux-amd64.tar.gz.sha256sum"
printf '%s  helm.tar.gz\n' "$(awk '{print $1}' helm.sha256)" | sha256sum --check --status
tar -xzf helm.tar.gz linux-amd64/helm
install -m 755 linux-amd64/helm "$ROOT/.tools/bin/helm"
curl --fail --location --output kubectl "https://dl.k8s.io/release/$KUBE/bin/linux/amd64/kubectl"
curl --fail --location --output kubectl.sha256 "https://dl.k8s.io/release/$KUBE/bin/linux/amd64/kubectl.sha256"
printf '%s  kubectl\n' "$(cat kubectl.sha256)" | sha256sum --check --status
install -m 755 kubectl "$ROOT/.tools/bin/kubectl"
cd "$ROOT"
if [ ! -d .tools/kubespray ]; then
  git clone --depth 1 --branch "$KSPRAY" https://github.com/kubernetes-sigs/kubespray.git .tools/kubespray
fi
test "$(git -C .tools/kubespray rev-parse HEAD)" = 9751ea6f63244e433a7a6263d9ecf381e57bb8e9
.venv/bin/pip install -r .tools/kubespray/requirements.txt -r requirements.txt
echo "Tools installed. Run: export PATH=\"$ROOT/.tools/bin:\$PATH\""
