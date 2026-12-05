# 구성과 설계 의도

같은 서비스를 PC의 Vagrant와 AWS EC2에 각각 구성했다. 서버 준비 방식과 공개 범위가 다르며, Kubernetes 이후는 Kubespray → bootstrap → Argo CD로 역할을 나눈다.

## 물리 구성

| 노드 | Vagrant IP · RAM | AWS 사설 IP · 유형 · RAM | 역할 |
|---|---|---|---|
| bastion | 192.168.56.5 · 2GiB | 10.42.10.5 · t4g.small · 2GiB | 설치 도구·kubectl·SSH 중계 |
| cp1 | 192.168.56.10 · 3GiB | 10.42.10.10 · t4g.medium · 4GiB | Kubernetes API·etcd |
| worker1 | 192.168.56.11 · 8GiB | 10.42.10.11 · t4g.large · 8GiB | Gateway·Argo CD·Ceph |
| worker2 | 192.168.56.12 · 6GiB | 10.42.10.12 · t4g.large · 8GiB | PG·Keycloak·웹·Prometheus |

노드당 CPU는 2개다. Bastion은 Kubernetes 노드가 아니다. Vagrant는 x86 VM, AWS는 ARM64이며 AWS 서울 리전 단일 AZ를 사용한다. AWS VPC는 `10.42.0.0/16`, public subnet은 `10.42.10.0/24`다. Bastion과 worker1은 고정 EIP를 사용하고 나머지 노드도 다운로드용 공인 IPv4를 가진다.

```mermaid
flowchart LR
  PC[관리 PC] --> B[Bastion]
  B --> CP[cp1 · API와 etcd]
  B --> W1[worker1 · 진입점과 저장소]
  B --> W2[worker2 · 애플리케이션]
  Browser[브라우저] --> W1
  W1 --> W2
```

AWS에는 EKS·RDS·로드밸런서·NAT Gateway를 사용하지 않는다. Bastion SSH는 관리자 IP /32에서만 허용하고, Kubernetes 노드의 관리 포트는 인터넷에 공개하지 않는다. worker1의 443은 서비스, 80은 ACME 인증서 검증용이다.

## 요청과 데이터 흐름

```mermaid
flowchart LR
  U[브라우저] -->|HTTPS| G[Cilium Gateway]
  G -->|/| A[OAuth2 Proxy]
  A -->|인증된 요청| N[Nginx]
  A <-->|로그인 확인| K[Keycloak]
  G -->|/auth| K
  K --> PG[PostgreSQL]
  N -->|HTML·PDF 읽기| C[Ceph RBD]
  PG -->|계정 데이터| C
  G -->|/argocd| CD[Argo CD]
  Git[Git 선언] --> CD
  P[Prometheus] -->|지표 수집| C
  P -->|시계열 저장| C
  D[Ceph Dashboard] -->|그래프 조회| P
```

TLS는 Cilium Gateway에서 종료하고 내부 서비스에는 HTTP로 전달한다. Cilium은 통신·Gateway·NetworkPolicy를 담당한다. Cilium 설치만으로 외부 IP·공유기 포트 전달·AWS 방화벽·인증서까지 준비되는 것은 아니다.

Keycloak은 로그인 서비스이고 PG는 그 계정·realm·클라이언트 설정을 저장한다. 이력서 파일은 PG에 넣지 않는다. Nginx는 이력서 PVC를 읽기 전용으로 연결하며 업로드 API는 없다.

| 저장 대상 | PVC | 요청 용량 |
|---|---|---|
| Keycloak DB | `keycloak/postgres-data-ceph` | 4Gi |
| 이력서 | `resume/resume-content` | 1Gi |
| Prometheus | `rook-ceph/prometheus-data` | 1Gi |

세 PVC는 `rook-resume-rbd`를 사용한다. 요청 용량과 실제 사용량은 다르다. Ceph는 raw 20GiB 디스크·단일 MON/MGR/OSD·복제 1이다. PV의 `Retain`은 삭제 후 볼륨을 남기는 정책이며 백업을 대신하지 않는다. Prometheus는 24시간·256MB 보존 한도로 최소 운영한다.

## GitOps 설치 순서

bootstrap은 Secret·TLS·Argo CD·AppProject와 상위 `lab` Application을 준비한다. AWS는 TLS Secret이 없는 첫 설치에서 ACME 초기 발급도 수행한다. 서비스 자원은 Argo CD가 설치한다.

| 범위 | Wave | 설치 대상과 다음 단계 조건 |
|---|---|---|
| lab | 10 → 20 | platform 준비 후 resume 등록 |
| platform | 0 | Rook·CSI CRD와 Operator |
| platform | 10 | CephCluster Ready |
| platform | 20 | Ceph 풀·StorageClass |
| platform | 25 | PG PVC·Gateway·기본 Service·AWS 인증서 갱신 자원 |
| platform | 30 → 40 | PostgreSQL Ready → Keycloak Ready |
| platform | 45 → 50 | 계정 설정 스크립트 → realm·사용자·클라이언트 설정 Job |
| platform | 60 | Prometheus |
| platform | 65 → 70 | Dashboard 검사 스크립트 → 그래프 연결 검사 Job |
| resume | -10 → -5 → 0 | PVC·설정 → 빈 볼륨 샘플 초기화 → 웹·인증 프록시 |

wave는 한 Application 안에서의 순서다. 부모 `lab`에는 자식의 Synced·Healthy와 Sync/Hook 성공을 확인하는 사용자 정의 health 검사가 있다. 이를 통해 platform 준비 전에 resume이 진행되는 것을 막는다. 설치 뒤에는 두 앱이 각자의 변경을 동기화한다.

platform의 자동 prune은 끄고 Ceph·StorageClass·PVC에 삭제 보호를 둔다. seed Job은 기존 HTML·PDF를 보존한다. 개인 파일 교체는 별도 publish 명령으로 수행한다.

## 접속과 계정

| 용도 | Vagrant | AWS |
|---|---|---|
| 이력서 | `https://192.168.56.11:8443/` | `https://52.79.136.74/` |
| Argo CD | 기본 주소 + `/argocd/` | 기본 주소 + `/argocd/` |
| Keycloak 관리 | 기본 주소 + `/auth/admin/master/console/` | SSH 터널 `http://127.0.0.1:18081/auth/admin/master/console/` |
| Ceph Dashboard | 기본 주소 + `/ceph-dashboard/` | SSH 터널 `http://127.0.0.1:17000/ceph-dashboard/` |
| TLS | 실습 CA, PC에서 신뢰 등록 | 공인 IP 인증서, CronJob 갱신 |

AWS 주소는 2026-12-05 구성값이다. 새 설치의 주소는 Terraform 출력으로 확인하고 GitOps 설정과 맞춘다. Prometheus는 외부에 직접 공개하지 않는다. Ceph Dashboard는 Keycloak SSO가 아닌 별도 Ceph 계정을 사용한다.

| 계정 | 소속과 허용 작업 |
|---|---|
| `viewer` | Keycloak 사용자, 이력서 열람 |
| `operator` | Keycloak 사용자, 이력서 열람과 Argo CD 앱·로그 조회 및 관리 |
| `lab-admin` | Keycloak 관리 사용자 |
| Ceph `admin` | Ceph Dashboard 관리 사용자 |
| `service-resume` | resume namespace의 Kubernetes ServiceAccount, 웹 Pod 실행 신원 |

`service-resume`은 웹 로그인 계정이 아니다. Pod의 `serviceAccountName`에 지정하고 API 토큰 자동 마운트를 끄며, API 권한을 부여하는 RoleBinding을 만들지 않는다. 웹 Pod에는 읽기 전용 파일 연결과 NetworkPolicy를 적용한다. 추후 API 접근이 필요해지면 그 기능에 필요한 리소스·동작만 별도 Role로 허용한다.

## 제약과 확인 범위

단일 제어 노드·저장 노드·진입점이므로 해당 노드 장애 시 중단된다. Ceph의 `POOL_NO_REDUNDANCY` 경고는 이 구성에서 예상되지만 다른 HEALTH_WARN 원인까지 무시하지 않는다. AWS는 AES256K 설정을 사용하며 Vagrant의 기존 커널 호환 설정과 차이가 있다.

기존 환경에서 확인한 범위는 GitOps 전환·재실행, 기존 PVC·파일·계정 유지, 로그인·권한·그래프다. AWS에서는 공인 HTTPS·관리 경로 차단과 재부팅 후 복구도 확인했다. 새 VM/EC2를 모두 만든 상태에서 전체 설치 절차를 다시 수행하는 검증은 남아 있다. 이번 문서 정리의 검사는 코드와 문서의 일치 여부에 한정한다.
