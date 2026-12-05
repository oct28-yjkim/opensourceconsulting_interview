#!/usr/bin/env bash
# 상태를 숨기지 않고 kubectl 출력 그대로 보여준다. 정상 기준은 README의 점검 표에 있다.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
kubectl get nodes
kubectl get deployments,statefulsets,daemonsets -A
kubectl get pvc -A
kubectl get gateways,httproutes -A
kubectl -n rook-ceph get cephcluster,cephblockpool
kubectl -n argocd get application resume
