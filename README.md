# EC2 Kubespray + Argo CD 실습

AWS EC2 4대에서 Kubernetes를 직접 운영한다. Kubespray로 클러스터를 만든 뒤, 고정 버전 Argo CD를 bootstrap하고 서비스 설치는 GitOps로 진행한다. EKS·RDS·외부 Load Balancer는 사용하지 않는다.

- [이력서](https://52.79.136.74/) · [Argo CD](https://52.79.136.74/argocd/)
- [구성·설치·계정·관리 터널·비용](docs/aws.md)
- [실제 검증 기록과 한계](docs/aws-verification.md)
- 로컬 VM 구성은 별도 [codex/vagrant-lab 브랜치](https://github.com/oct28-yjkim/opensourceconsulting_interview/tree/codex/vagrant-lab)에 있다.

## 설치 구조

```text
Terraform: EC2·VPC·EBS
  → Kubespray: Kubernetes·Cilium
    → bootstrap: 디스크/시간 검사·Secret·공인 TLS·Argo CD·AppProject
      → lab
        ├─ wave 10: platform
        │   Operator/CSI → Ceph → Pool/StorageClass → PVC/Gateway
        │   → PostgreSQL → Keycloak → 계정 설정 Job → Prometheus → Dashboard 검사 Job
        └─ wave 20: resume
            PVC/설정 → 기존 파일 보존 또는 샘플 초기화 Job → 웹/인증 프록시
```

상위 Application의 Lua health 검사는 자식의 `Synced`, `Healthy`, Sync/Hook 성공을 확인한다. `platform`은 Rook·CSI 공식 Helm 차트와 자체 플랫폼 차트를 함께 관리하며 자동 prune을 끈다. PVC·Ceph·StorageClass에는 삭제 보호 설정이 있다. bootstrap은 기존 비밀번호를 재사용하고 서비스 자원을 중복 설치하지 않는다.

## 현재 환경에서 실행

WSL의 `/home/yjkim/work/opensourceconsulting_interview-aws`에서 실행한다.

```bash
bash scripts/aws-sync-runtime.sh
bash scripts/aws-lab.sh bootstrap
bash scripts/aws-lab.sh verify --deep
```

새 환경은 Terraform 검토·적용 → `aws-cluster.sh` → `aws-runtime.sh` → `aws-lab.sh bootstrap` 순서다. 기존 클러스터의 GitOps 재실행에는 Terraform apply가 필요하지 않다. AWS용 주소는 `gitops/aws/*-values.yaml`을 실제 Terraform 출력에 맞춰 설정하고, 검사된 EBS 경로는 bootstrap이 전달한다.

## 소스 위치

| 경로 | 역할 |
|---|---|
| `infra/`, `inventory/aws/` | EC2 및 Kubespray 설정 |
| `gitops/bootstrap/` | `platform`, `resume` Application |
| `gitops/platform/` | Helm 플랫폼 선언·설정 Job·인증서 CronJob |
| `gitops/aws/` | AWS 환경 값과 이력서 Kustomize |
| `scripts/aws-lab.sh` | bootstrap·검증·관리 터널 명령 |
| `vagrant/payload/` | 기존 경로를 유지한 공통 bootstrap·검증·명시적 콘텐츠 게시 도구 |
| `aws/` | AWS 준비·인증서 수동 검사·유지보수 검증 |

웹 계정은 `viewer`, Argo CD SSO는 `operator`다. 비밀번호·키·DB 백업·실제 이력서는 Git에 포함하지 않는다. 기존 PVC의 HTML/PDF는 동기화로 덮어쓰지 않으며, 새 빈 PVC에는 공개 샘플 HTML만 초기화한다.

단일 AZ·CP·OSD 구성으로 HA가 아니다. Ceph 복제 1의 `POOL_NO_REDUNDANCY` 경고를 유지한다. 현재 AWS 자원은 실행 중이며 종료 태그는 자동 삭제 예약이 아니다.
