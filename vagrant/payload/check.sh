#!/usr/bin/env bash
# 역할: 클러스터와 서비스 상태 조회
# 실행: lab check → Bastion
# 입출력·영향: kubeconfig → 노드·PVC·Gateway·Application 출력; 로그인 검사는 하지 않음
# 상태를 숨기지 않고 kubectl 출력 그대로 보여준다. 정상 기준은 README의 점검 표에 있다.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
kubectl get nodes
kubectl get deployments,statefulsets,daemonsets -A
kubectl get pvc -A
kubectl get gateways,httproutes -A
kubectl -n rook-ceph get cephcluster,cephblockpool
kubectl -n argocd get applications
