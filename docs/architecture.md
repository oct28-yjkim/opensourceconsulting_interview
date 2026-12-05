# Kubernetes 면접 실습 환경 아키텍처

기준일: 2026년 12월 4일  
상태: 2차 AWS 환경의 배포 전 설계 기준안

먼저 [1차 Vagrant 실습](vagrant.md)에서 로컬 클러스터를 구성하고, 이후 이 문서의 AWS 환경으로 전환한다. 로컬과 AWS는 서버 크기·주소·진입 포트가 다르며, 아래 비용은 AWS 운영 비용이다.

외부에서 로그인 후 이력서를 열람할 수 있는 Kubernetes 실습 환경을 구성한다. 2주 동안 적은 트래픽으로 운영하며, Kubernetes 구성부터 인증, GitOps 배포, 영속 스토리지까지 설명하고 검증하는 것이 목적이다.

**Control Plane 1대, Worker 2대, Bastion 1대**를 같은 가용 영역에 배치한다. 고정 공인 IP 하나로 웹 서비스를 제공하고, Cilium Gateway가 경로별로 요청을 전달한다. Rook-Ceph는 OSD 1개와 복제 1개로 구성하는 실습용이며 고가용성을 제공하지 않는다.

## 요구사항과 설계 결정

| 항목 | 설계 |
|---|---|
| 운영 기간 | 약 2주 |
| Kubernetes | Kubespray로 설치하는 자체 관리 클러스터, Control Plane 1대 + Worker 2대 |
| 외부 접근 | 도메인 없이 고정 공인 IPv4와 HTTPS 사용 |
| 네트워크 | Cilium CNI + Gateway API |
| 배포 관리 | Argo CD |
| 사용자 인증 | Keycloak, 이력서 앞단에 OAuth2 Proxy |
| 이력서 저장 | Ceph RBD PVC, 앱에서 읽기 전용으로 마운트 |
| 이력서 Pod 계정 | Kubernetes ServiceAccount `service-resume` |
| Keycloak 데이터 | PostgreSQL과 별도 EBS 디스크 |
| 관리자 접속 | Bastion을 통한 SSH 및 터널 |
| 비용 기준 | 2주 약 11만 원, 예산 12만 원 |
| 가용성 | 비용을 우선한 단일 가용 영역·비 HA 실습 환경 |

`service-resume`는 이 설계에서 이력서 Pod에 연결할 ServiceAccount 이름이다. 웹 애플리케이션 이름이나 Kubernetes Service 이름과는 구분한다.

## 전체 구성

```mermaid
flowchart TB
    Browser["외부 사용자 / 면접관"] --> EIP["Worker 1 고정 공인 IP<br/>HTTPS 443"]
    EIP --> Gateway["Cilium Gateway"]

    Gateway -->|"/"| Proxy["OAuth2 Proxy<br/>로그인 확인"]
    Gateway -->|"/oauth2"| Proxy
    Proxy --> App["이력서 웹사이트<br/>ServiceAccount: service-resume"]
    Proxy -. "OIDC 로그인 연동" .-> Keycloak["Keycloak"]
    Gateway -->|"/auth"| Keycloak
    Gateway -->|"/argocd"| Argo["Argo CD"]
    Argo -. "운영자 OIDC 로그인" .-> Keycloak

    Keycloak --> DB["PostgreSQL<br/>전용 EBS"]
    App --> PVC["읽기 전용 PVC 마운트"]
    PVC --> Ceph["Rook-Ceph RBD<br/>OSD 1개 / 복제 1개"]

    PC["관리자 PC"] --> Bastion["Bastion<br/>관리자 공인 IP만 SSH 허용"]
    Bastion --> CP["Control Plane<br/>사설 IP"]
    Bastion --> Workers["Worker 1 / Worker 2<br/>사설 IP"]
```

실선은 서비스 요청이나 데이터 접근, 점선은 인증 연동 관계를 나타낸다. OIDC 로그인 화면 이동과 콜백은 사용자 브라우저를 통해 이루어진다. 위 그림의 인증 연동선이 로그인 과정 전체를 서버 간 통신으로만 표현하는 것은 아니다.

## 서버별 배치

AWS 서울 리전 `ap-northeast-2`, 단일 가용 영역, Ubuntu 24.04 ARM64를 기준으로 한다.

| 서버 | 인스턴스 | vCPU / 메모리 | 주요 구성요소 | 디스크 |
|---|---|---|---|---|
| Control Plane | `t4g.small` | 2 / 2 GiB | API Server, Scheduler, Controller Manager, etcd | OS gp3 20 GiB |
| Worker 1 | `t4g.large` | 2 / 8 GiB | 외부 Gateway, Argo CD, Ceph MON·MGR·OSD | OS 20 GiB + Ceph raw EBS 20 GiB |
| Worker 2 | `t4g.medium` | 2 / 4 GiB | Keycloak, PostgreSQL, OAuth2 Proxy, 이력서 앱 | OS 20 GiB + PostgreSQL EBS 5 GiB |
| Bastion | `t4g.small` | 2 / 2 GiB | SSH 중계와 관리 터널 | OS gp3 20 GiB |

Cilium 에이전트와 필요한 CSI 노드 플러그인은 해당 노드에 DaemonSet으로 배치한다. 표는 주요 워크로드의 배치 기준이며 모든 시스템 Pod를 한 서버에만 배치한다는 뜻은 아니다.

Ceph는 저장할 파일이 작아도 MON·MGR·OSD와 CSI 구성요소가 메모리를 사용하므로 Worker 1에 8 GiB를 배정한다. Control Plane 2 GiB와 Worker 2의 4 GiB는 시작 사양이다. 설치 후 실제 메모리 사용량, OOM, Pod Pending 여부를 확인한다. 컨테이너 이미지는 ARM64를 지원해야 한다.

## 네트워크와 관리 접근

### VPC 구조

| 항목 | 설계값 |
|---|---|
| VPC CIDR | `10.42.0.0/16` |
| Public Subnet | `10.42.10.0/24` |
| Bastion 사설 IP | `10.42.10.5` |
| Control Plane 사설 IP | `10.42.10.10` |
| Worker 1 사설 IP | `10.42.10.11` |
| Worker 2 사설 IP | `10.42.10.12` |
| 인터넷 경로 | Internet Gateway |
| 고정 공인 IP | Worker 1과 Bastion에 각각 Elastic IP |
| 공인 IPv4 수 | 총 4개, 서버당 1개 |

위 사설 IP는 배포 시 사용할 설계값이며 아직 할당된 실제 자원이 아니다.

NAT Gateway 비용을 피하기 위해 네 서버 모두 public subnet에 두고 공인 IP로 패키지와 이미지를 내려받는다. 노드 간 통신과 관리는 사설 IP를 사용한다. Public subnet 배치와 외부 인바운드 허용은 별개이며, 보안 그룹으로 접근 범위를 제한한다.

Elastic IP는 서버의 자동 할당 공인 IP를 대체하므로 Worker 1과 Bastion에 공인 IP가 두 개씩 필요한 것은 아니다. EKS, ALB/NLB, NAT Gateway, RDS는 기본 구성에 포함하지 않는다.

### 접근 정책

| 출발지 | 목적지 | 허용 목적 |
|---|---|---|
| 인터넷 | Worker 1 TCP 443 | 이력서, 로그인, Argo CD HTTPS |
| 인터넷 | Worker 1 TCP 80 | 인증서 발급·갱신 HTTP-01 검증 |
| 관리자 공인 IP `/32` | Bastion TCP 22 | SSH |
| Bastion | Kubernetes 노드 TCP 22 | 설치·관리 |
| Bastion | Control Plane TCP 6443 | Kubernetes API 터널 |
| Kubernetes 노드 상호 간 | 클러스터 내부 통신 | Kubernetes, Cilium, Ceph 통신 |
| 노드 | 인터넷 | OS 패키지, 이미지, 필요한 외부 서비스 접근 |

클러스터 내부 통신은 같은 클러스터 보안 그룹끼리 허용하는 방식으로 시작한다. SSH와 API도 내부 노드 사이에서는 이 규칙의 영향을 받지만 인터넷에는 직접 공개하지 않는다.

관리자 PC는 Bastion을 경유해 노드에 접속한다. Kubernetes API와 Ceph Dashboard는 SSH 터널을 통해 사용한다. 면접관에게는 HTTPS 웹 주소를 전달한다. 이 사용 방식에서는 OpenVPN을 기본 구성에 넣지 않는다.

## 외부 URL과 TLS

아래 `<PUBLIC_IP>`는 Worker 1의 Elastic IP 자리표시자다.

| URL | 대상 | 인증 및 권한 |
|---|---|---|
| `https://<PUBLIC_IP>/` | OAuth2 Proxy → 이력서 앱 | Keycloak 로그인 후 열람 |
| `https://<PUBLIC_IP>/oauth2/` | OAuth2 Proxy 로그인·콜백 처리 | OIDC 상태 검증 |
| `https://<PUBLIC_IP>/auth/` | Keycloak | 로그인 및 OIDC 엔드포인트 |
| `https://<PUBLIC_IP>/argocd/` | Argo CD | 운영자에게만 권한 부여 |
| Ceph Dashboard, Kubernetes API | 내부 관리 엔드포인트 | Bastion 경유 |

Cilium은 공인 IP를 발급하는 제품이 아니라 클러스터 네트워크와 요청 전달을 담당한다. Worker 1에 고정 공인 IP를 연결하고 Cilium Gateway를 해당 노드의 host network 443 포트에 노출한다. DNS hostname 필드에는 IP를 넣지 않고, hostname을 생략한 listener와 경로 기반 HTTPRoute를 사용한다. [Cilium Gateway API 공식 문서](https://docs.cilium.io/en/stable/network/servicemesh/gateway-api/gateway-api/)

외부 TLS는 Gateway에서 종료한다. 이력서 앱은 ClusterIP 서비스로 두고, 공개 경로가 반드시 OAuth2 Proxy를 거치도록 한다. `/auth`, `/oauth2`, `/argocd` 경로는 기본 `/`보다 구체적인 경로로 연결한다.

도메인 없이 HTTPS를 제공하기 위해 Let's Encrypt의 공인 IP 인증서를 사용한다. IP 인증서는 약 6일로 유효기간이 짧으므로 PC가 꺼져 있어도 AWS 안에서 갱신되어야 한다. Certbot의 IP 인증서 지원을 사용하고, 발급 결과를 Gateway가 참조하는 TLS Secret에 반영한다. 80 포트는 HTTP-01 검증용으로 예약한다. [IP 인증서와 Certbot 공식 안내](https://letsencrypt.org/2026/03/11/shorter-certs-certbot.html)

갱신 작업은 Worker 1에 고정한 CronJob을 기준으로 설계한다. ACME 상태를 영속 보관하고 중복 실행을 막으며, 지정 TLS Secret 갱신 권한만 부여한다. 실제 배포에서는 발급뿐 아니라 갱신 후 Gateway 인증서 교체까지 확인한다.

## 인증과 권한

1. 사용자가 이력서 주소에 접속한다.
2. OAuth2 Proxy가 로그인 세션을 확인하고, 세션이 없으면 Keycloak으로 이동시킨다.
3. Keycloak 인증이 성공하면 OAuth2 Proxy의 콜백에서 응답을 검증하고 세션을 만든다.
4. 인증된 요청만 내부 이력서 서비스로 전달한다.

이력서와 Argo CD에는 서로 다른 OIDC client를 사용한다. 이력서 열람 계정에 Argo CD 관리 권한을 주지 않는다. Keycloak 로그인 화면을 공개하는 것과 Keycloak 관리 권한을 부여하는 것은 별개다.

Keycloak의 외부 기준 URL은 `https://<PUBLIC_IP>/auth`로 맞춘다. Argo CD는 `/argocd` 하위 경로와 로그인 콜백이 일치하도록 설정한다. Pod에서 외부 IP의 OIDC 주소에 접근 가능한지도 검증하며, 내부 통신 경로를 별도로 구성하더라도 외부 issuer 검증을 유지한다. [Keycloak hostname 설정](https://www.keycloak.org/server/hostname), [Argo CD 하위 경로 설정](https://argo-cd.readthedocs.io/en/stable/operator-manual/ingress/)

이력서 Pod에는 `service-resume` ServiceAccount를 연결하고 Kubernetes API 사용이 필요하지 않으면 토큰 자동 마운트를 끈다. 로그인 사용자와 Kubernetes ServiceAccount는 서로 다른 종류의 계정이다.

## 저장소와 데이터 보호

### 이력서 파일

Rook-Ceph는 Worker 1의 전용 raw EBS 20 GiB를 OSD 1개로 사용한다. MON 1개, MGR 1개, RBD pool 복제 수 1을 기준으로 한다. CephFS와 Object Gateway는 기본 범위에서 제외한다. Rook의 단일 노드 테스트 구성은 실습에 활용할 수 있지만 복제 1은 장애 복구용 중복 사본을 제공하지 않는다. [Rook 예제 구성](https://rook.io/docs/rook/latest-release/Getting-Started/example-configurations/)

이력서 앱은 Ceph RBD PVC를 읽기 전용으로 마운트하고 파일 업로드·수정·삭제 API를 제공하지 않는다. 원본 파일은 PC에도 보관한다. 앱에서의 읽기 전용 접근은 클러스터 관리자에 의한 PVC 삭제나 인프라 삭제까지 막는 보호 기능은 아니다.

### 로그인 데이터

Keycloak 사용자, client, realm 설정은 PostgreSQL에 저장한다. PostgreSQL은 Worker 2의 별도 EBS 5 GiB를 마운트한 local PV를 사용하고 node affinity로 Worker 2에 고정한다.

이렇게 하면 Ceph 장애가 로그인 DB의 저장소 장애로 직접 이어지는 것을 피할 수 있다. 다만 Worker 2 장애 시 다른 노드로 자동 전환되는 DB 구성은 아니다.

## 구성 관리와 배포 역할

| 도구 | 관리 범위 |
|---|---|
| Terraform | VPC, Subnet, 보안 그룹, EC2, EIP, EBS |
| Kubespray | Kubernetes, container runtime, Cilium, Gateway API 기반 구성 |
| 초기 bootstrap | Argo CD 최초 설치, 필요한 초기 설정과 Secret 전달 |
| Argo CD | 애플리케이션과 플랫폼 선언형 설정 동기화 |

Kubespray와 Argo CD가 동일한 리소스를 동시에 관리하지 않도록 경계를 나눈다. Git에는 선언형 설정을 보관하고 비밀번호, 개인키, kubeconfig, Terraform state는 포함하지 않는다. 구체적인 버전 조합과 설치 명령은 구현 단계에서 확정한다.

## 2주 예상 비용

서울 리전 Linux On-Demand, 14일 336시간 연속 가동, gp3 105 GiB, 공인 IPv4 4개 기준이다. EBS는 월 30일로 단순 환산한다.

| 항목 | 계산 기준 | 예상 비용 |
|---|---|---:|
| EC2 4대 | small 2대 + medium 1대 + large 1대, 합계 시간당 $0.1664 | $55.91 |
| gp3 105 GiB | GiB당 월 $0.0912 × 14/30 | $4.47 |
| 공인 IPv4 4개 | 시간당 $0.005 × 4 × 336 | $6.72 |
| 합계 | 무료 체험·크레딧 적용 전 | **약 $67.10** |

환율 $1 = 1,500원, VAT 10%를 가정하면 약 **110,700원**이다. 예산은 **12만 원**으로 잡는다. 트래픽 증가, 스냅샷, 사양 증설, 환율 변동은 별도이며 무료 체험이나 계정 크레딧은 기본 예산에서 차감하지 않는다. [AWS 서울 리전 공개 단가](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/ap-northeast-2/index.csv), [AWS 공인 IPv4 요금](https://aws.amazon.com/vpc/pricing/)

T4g는 Standard CPU credit 모드를 기준으로 한다. 크레딧을 소진하면 성능이 제한될 수 있으므로 설치 중과 실제 시연 시의 사용량을 확인한다.

## 장애 범위와 검증 항목

| 상황 | 예상 영향 |
|---|---|
| Control Plane 중단 | Kubernetes API와 스케줄링 중단, 기존 Pod의 서비스 지속 여부는 해당 Pod와 데이터 경로 상태에 따름 |
| Worker 1 중단 | 공개 진입점, Argo CD, Ceph 사용 불가 |
| Worker 2 중단 | 이력서 앱, 인증 프록시, Keycloak, DB 사용 불가 |
| Bastion 중단 | 관리 접속 중단, 기존 웹 서비스에는 직접 영향 없음 |
| Ceph 디스크 손실 | 복제 1이므로 저장 데이터 복구를 보장하지 못함 |
| IP 인증서 갱신 실패 | 인증서 만료 후 정상적인 HTTPS 접속과 로그인에 영향 |

구현 후 다음 항목으로 설계가 실제로 동작하는지 확인한다.

- 외부 네트워크에서 HTTPS 접속과 Keycloak 로그인 후 이력서 열람.
- 비로그인 상태의 이력서 접근 차단과 인증 프록시 우회 경로 부재.
- 이력서 열람 계정으로 Argo CD 관리 기능 접근 차단.
- 이력서 Pod의 `service-resume` 연결과 파일 읽기 전용 접근.
- Pod 재생성 후 Ceph 파일 및 PostgreSQL 데이터 유지.
- PC가 꺼져 있어도 인증서 자동 갱신과 Gateway 반영.
- 노드별 메모리, CPU credit, Pending·OOM 여부.
- 구성도, 실제 확인 결과, 실제 발생한 장애의 원인과 해결 과정 기록.

이 설계는 적은 트래픽의 면접 실습을 위한 시작점이다. 외부 진입점, Control Plane, Ceph, PostgreSQL의 고가용성은 후속 확장 범위로 둔다.

