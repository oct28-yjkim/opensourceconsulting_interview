#!/usr/bin/env bash
# 역할: Bastion 사용자 도구 준비
# 실행: aws-runtime.sh → Bastion ubuntu 사용자
# 입출력·영향: /opt/interview → Python·kubectl 설치; prepare 인수 없으면 kubeconfig 수정·클러스터 검사
set -euo pipefail
umask 077
cd /opt/interview
python3 -m venv .venv
.venv/bin/pip install 'PyYAML==6.0.3' 'cryptography==46.0.3' 'bcrypt==5.0.0'
mkdir -p "$HOME/.local/bin" .cache
ARCH="$(uname -m)"
case "$ARCH" in aarch64) ARCH=arm64;; x86_64) ARCH=amd64;; *) exit 1;; esac
if [ ! -x "$HOME/.local/bin/kubectl" ]; then
  curl -fsSL "https://dl.k8s.io/release/v1.36.4/bin/linux/$ARCH/kubectl" -o .cache/kubectl
  curl -fsSL "https://dl.k8s.io/release/v1.36.4/bin/linux/$ARCH/kubectl.sha256" -o .cache/kubectl.sha256
  printf '%s  .cache/kubectl\n' "$(cat .cache/kubectl.sha256)" | sha256sum -c -
  install -m 755 .cache/kubectl "$HOME/.local/bin/kubectl"
fi
if [ "${1:-}" = prepare ]; then exit 0; fi
cluster_name="$("$HOME/.local/bin/kubectl" config view -o 'jsonpath={.contexts[0].context.cluster}')"
"$HOME/.local/bin/kubectl" config set-cluster "$cluster_name" --server=https://10.42.10.10:6443
"$HOME/.local/bin/kubectl" get nodes -o wide
.venv/bin/python verify-lab.py --stage cluster --wait 900
