# 구성과 접근 경로

Vagrant와 AWS는 같은 Kubernetes·GitOps 정의를 사용합니다. 환경 파일에서 VM/EC2 생성 방법, IP, TLS 방식, 관리 화면 공개 범위만 구분합니다.

## 물리 구성

| 서버 | 역할 | Vagrant | AWS |
|---|---|---|---|
| bastion | 설치·kubectl·SSH 경유 | 192.168.56.5, 2 GiB | 10.42.10.5, t4g.small |
| cp1 | Control Plane·etcd | 192.168.56.10, 3 GiB | 10.42.10.10, t4g.medium |
| worker1 | Cilium 진입점·Argo CD·Ceph | 192.168.56.11, 8 GiB | 10.42.10.11, t4g.large |
| worker2 | PostgreSQL·Keycloak·웹·Prometheus | 192.168.56.12, 6 GiB | 10.42.10.12, t4g.large |

Vagrant는 Ubuntu 24.04 amd64, AWS는 Ubuntu 24.04 ARM64입니다. Bastion은 관리 전용이며 Kubernetes에 등록하지 않습니다.

Ceph는 worker1의 별도 20 GiB 디스크에 세 데이터 볼륨을 저장합니다. AWS는 OS EBS 20 GiB × 4대와 Ceph EBS 20 GiB로 총 100 GiB를 사용합니다.

AWS는 단일 가용 영역의 공인 서브넷에 배치합니다. EC2마다 공인 IP가 있으며 Bastion·worker1은 고정 EIP를 사용합니다. 보안 그룹은 worker1의 80/443과 관리자 IP에서 Bastion으로 들어오는 SSH만 외부에 허용합니다.

## Kubernetes 논리 구성

```mermaid
flowchart LR
    Browser[브라우저] -->|HTTPS| Gateway[Cilium Gateway / worker1]
    Gateway -->|/| Proxy[OAuth2 Proxy]
    Proxy --> Web[이력서 웹]
    Proxy <-->|OIDC| KC[Keycloak]
    Gateway -->|/auth| KC
    Gateway -->|/argocd| Argo[Argo CD]
    Argo <-->|OIDC| KC
    KC --> PG[PostgreSQL]
    Web --> ResumePVC[이력서 PVC]
    PG --> PGPVC[DB PVC]
    Prom[Prometheus] --> PromPVC[메트릭 PVC]
    ResumePVC & PGPVC & PromPVC --> Ceph[Rook Ceph RBD]
    Dashboard[Ceph Dashboard] --> Prom
    Admin[관리 PC] --> Bastion[Bastion]
    Bastion --> API[Kubernetes API]
```

Cilium Envoy가 HTTPS를 종료하고 HTTPRoute로 서비스에 전달합니다. AWS의 hostNetwork Gateway는 worker1에서 실행합니다. Vagrant는 서비스 전용 Host-only 망에서 Cilium LoadBalancer VIP `192.168.57.100`을 사용하며 두 Worker가 L2 광고 후보입니다. Vagrant는 로컬 CA, AWS는 공인 인증서를 사용합니다.

AWS는 worker1 EIP의 443으로 이력서·Argo CD·로그인용 Keycloak realm을 제공합니다. Keycloak 관리자 화면과 Ceph Dashboard는 Bastion SSH 터널로만 접근합니다. Vagrant는 서비스 VIP의 443으로 네 화면에 접속합니다. 노드·관리망 `192.168.56.0/24`와 서비스망 `192.168.57.0/24`는 서로 다른 가상 네트워크이며, 서비스 NIC에서 SSH/API/NodePort 접근을 차단합니다. 실제 주소는 [Vagrant 절차](vagrant.md)와 [AWS 절차](aws.md)에 있습니다.

## 설치 책임과 순서

| 담당 | 관리 범위 |
|---|---|
| Vagrant / Terraform | 서버·네트워크·전용 디스크 |
| Kubespray | Kubernetes·containerd·Cilium·Gateway API |
| Bootstrap | 전용 디스크 확인·기존 Secret·TLS·Argo CD·최상위 Application |
| Argo CD `platform` | Rook/CSI·Ceph·DB·Keycloak·Gateway·Prometheus·설정 Job |
| Argo CD `resume` | 서비스 계정·PVC·웹·OAuth2 Proxy·HTTPRoute |

상위 `lab`의 wave 10은 platform, wave 20은 resume입니다. 자식 Application이 `Synced`·`Healthy`이고 Sync가 `Succeeded`여야 다음 단계로 넘어갑니다. 세부 순서는 [자동 Sync 흐름](code-reading.md#4-자동-sync-순서를-확인한다)에 있습니다.

## 데이터와 권한

| 사용처 | PVC | 크기 |
|---|---|---|
| PostgreSQL | `keycloak/postgres-data-ceph` | 4 GiB |
| 이력서 HTML/PDF | `resume/resume-content` | 1 GiB |
| Prometheus | `rook-ceph/prometheus-data` | 1 GiB |

세 PVC 모두 `rook-resume-rbd` StorageClass를 사용하며 PV reclaim policy는 `Retain`입니다. 단일 OSD·복제 수 1이므로 데이터 복제에 의한 장애 복구는 제공하지 않습니다. Prometheus는 24시간·256 MB 보존 상한을 둡니다.

`service-resume`은 **웹 Pod의 Kubernetes ServiceAccount 이름**입니다. API 토큰 자동 마운트와 API 권한을 부여하지 않으며 콘텐츠 PVC와 컨테이너 루트 파일시스템은 읽기 전용입니다. NetworkPolicy로 웹 접근을 로그인 프록시로 제한합니다.

| 사용자 | 용도 |
|---|---|
| `viewer` | Keycloak 로그인 후 이력서 조회 |
| `operator` | Keycloak SSO로 Argo CD 앱·Pod 로그 조회 |
| `lab-admin` | Keycloak 관리 |
| Argo CD `admin` | SSO 장애 시 로컬 관리 |
| Ceph `admin` | 별도 Ceph Dashboard 로그인 |

PostgreSQL은 Keycloak realm·사용자·클라이언트를 영속화합니다. 비밀번호와 개인 이력서 파일은 Git 밖에 둡니다.

## 구축 의견

서비스 운영에 사용할 별도 개인 장비가 없어 AWS EC2 기반으로 제공했습니다.

### 구축 과정

- 비용을 줄이기 위해 고가용성(HA)은 적용하지 않았습니다.
- Ceph Dashboard용 기본 모니터링만 구성했으며, 서비스 전반의 모니터링·알림과 무중단 배포는 아직 적용하지 않았습니다. 추후 시간이 확보되면 보완할 계획입니다.

Ceph에는 복제 수 1 경고가 있으며, Vagrant에는 인증키 호환 경고도 남습니다. `Retain`과 삭제 보호는 별도 백업을 대신하지 않습니다.
