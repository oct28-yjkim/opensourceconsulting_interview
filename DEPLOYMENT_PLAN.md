# 개인 PC에서 AWS로 Kubernetes 면접 환경 배포 계획

작성 기준: 2026년 12월 4일, 서울 리전 `ap-northeast-2`, 2주 실습.

Windows PC의 WSL2 Ubuntu를 배포 작업 환경으로 사용한다. Terraform으로 AWS 자원을 만들고, Kubespray로 Kubernetes와 Cilium을 설치한다. Argo CD에서 Rook-Ceph, Keycloak, PostgreSQL, OAuth2 Proxy, 이력서 앱을 배포한다. 도메인을 구매하지 않고 고정 공인 IP와 HTTPS 경로로 접속한다.

현재 단계는 계획 작성이다. AWS 계정은 있지만 PC 인증 연결은 아직이다. 인프라 코드 작성, 도구 설치·업데이트, AWS 로그인과 실제 배포는 후속 작업이다.

## 현재 PC 상태와 준비할 도구

| 항목 | 확인한 상태 | 다음 작업 |
|---|---|---|
| 프로젝트 폴더 | `C:\Users\se4of\Documents\ChatGPT\Interview`, 초기 Git 저장소 | 이 계획을 기준으로 인프라·배포 코드 작성 |
| WSL | WSL2 Ubuntu 24.04.2 LTS, x86_64 | 배포 명령을 실행하는 환경으로 사용 |
| Python | WSL Python 3.12.3 | Kubespray 전용 가상환경과 requirements 준비 |
| AWS CLI | WSL 2.25.6 | 브라우저 로그인 사용을 위해 2.32.0 이상으로 업데이트 |
| kubectl | WSL 1.32.0 | 선택한 Kubernetes 서버와 호환되는 버전으로 업데이트 |
| Git | Windows·WSL에서 실행 파일 확인 | 코드 이력 관리 |
| Terraform·Ansible·Helm | WSL PATH에서 확인되지 않음 | 버전을 고정해 설치 |
| Docker | Windows·WSL에 실행 파일 존재 | 이미지 빌드 단계에서 엔진 연결 확인 |

실행용 체크아웃과 Python 가상환경은 WSL Linux 파일시스템의 `~/work/interview-infra` 등에 둔다. Windows 폴더는 문서 작성과 코드 검토에 사용할 수 있다. 두 위치는 Git으로 동기화하고, 서로 다른 Terraform 상태 파일을 만들어 독립 실행하지 않는다. WSL의 `/mnt/c` 경로에서 Ansible을 실행할 때는 Unix 권한과 설정 파일 탐색 차이를 확인해야 한다. [Ansible 설정 문서](https://docs.ansible.com/projects/ansible/latest/reference_appendices/config.html#avoiding-security-risks-with-ansible-cfg-in-the-current-directory)

## AWS 자원과 예산

| 역할 | EC2 | 메모리 | 디스크 | 주요 배치 |
|---|---|---:|---|---|
| Control Plane | `t4g.small` | 2 GiB | OS gp3 20 GiB | API server, etcd |
| Worker 1 | `t4g.large` | 8 GiB | OS 20 GiB + Ceph 전용 raw EBS 20 GiB | Ceph, Argo CD, 공개 Gateway |
| Worker 2 | `t4g.medium` | 4 GiB | OS 20 GiB + PostgreSQL EBS 5 GiB | Keycloak, PostgreSQL, OAuth2 Proxy, 이력서 앱 |
| Bastion | `t4g.small` | 2 GiB | OS 20 GiB | SSH 중계 |

모든 서버는 같은 가용 영역에 배치하고 Ubuntu 24.04 ARM64 이미지를 사용한다. PC는 x86_64이므로 이력서 컨테이너는 `linux/arm64`로 빌드하거나 멀티 아키텍처 이미지를 발행한다. 노드 사이 통신에는 VPC 사설 주소를 사용한다.

공인 IPv4는 총 4개로 계산한다. Worker 1과 bastion의 주소는 Elastic IP로 고정하고, 나머지 서버에는 자동 할당 공인 IP를 사용한다. Elastic IP는 해당 서버의 자동 할당 주소를 대체하므로 IP를 중복 산정하지 않는다. 모든 노드가 Internet Gateway를 통해 패키지·이미지를 내려받을 수 있는 public subnet 구성이다. 보안 그룹은 별도로 제한한다.

14일 336시간, 환율 1달러 1,500원 가정, VAT 10%를 반영하면 약 **110,714원**이다. `t4g.small` 무료 체험으로 Control Plane과 bastion의 합산 672시간이 모두 적용되면 약 **87,651원**이다. gp3 총 105 GiB와 IPv4 4개를 포함한다. 무료 체험은 2026년 12월 31일까지이며 계정·조직의 잔여 한도를 확인해야 한다. [AWS 공개 단가](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/ap-northeast-2/index.csv), [무료 체험 조건](https://aws.amazon.com/ec2/faqs/)

기본 예산은 12만 원으로 잡는다. 도메인 구매·유료 로드밸런서·NAT Gateway·EKS·RDS를 사용하지 않는 구성이다. 추가 트래픽·스냅샷·환율 차이는 별도다. T4g는 우선 Standard 모드로 설정해 초과 CPU 크레딧 요금을 피하되 크레딧 소진 시 성능이 제한될 수 있다. 2 GiB Control Plane이나 워커의 메모리가 부족하면 증설 전 비용을 다시 계산한다. 실제 사용량에 대한 검증은 배포 후 수행한다.

## 도메인 없는 HTTPS 접근

아래의 `<PUBLIC_IP>`는 Worker 1에 연결할 Elastic IP를 뜻하며 실제 주소가 아니다.

| URL 또는 경로 | 목적 |
|---|---|
| `https://<PUBLIC_IP>/` | OAuth2 Proxy를 거쳐 이력서 열람 |
| `https://<PUBLIC_IP>/auth/` | Keycloak 로그인 및 OIDC 엔드포인트 |
| `https://<PUBLIC_IP>/oauth2/callback` | 이력서 사이트 로그인 콜백 |
| `https://<PUBLIC_IP>/argocd/` | Argo CD UI |
| `https://<PUBLIC_IP>/argocd/auth/callback` | Argo CD 직접 OIDC 연동의 콜백 후보, 배포 설정과 일치 여부 검증 |

Cilium Gateway를 Worker 1의 host network 443 포트에 노출한다. IP를 Gateway의 DNS hostname 필드에 억지로 넣지 않고, hostname을 생략한 listener와 경로 기반 HTTPRoute를 사용한다. `/auth`, `/argocd`, `/oauth2`가 이력서 앱의 기본 `/` 경로보다 우선하도록 연결한다. 이력서 앱은 ClusterIP로 두어 인증 프록시를 우회하는 공개 경로를 만들지 않는다. [Cilium host network](https://docs.cilium.io/en/stable/network/servicemesh/gateway-api/gateway-api/#host-network-mode)

Keycloak에는 외부 URL `https://<PUBLIC_IP>/auth`를 명시하고, 내부 컨텍스트 경로와 프록시 헤더를 맞춘다. 이력서와 Argo CD에 서로 다른 OIDC client를 사용한다. 이력서 열람 계정에는 Argo CD 관리 권한을 주지 않는다. Argo CD의 root path와 UI base path는 `/argocd`로 맞추고, UI·로그인 콜백·CLI 접근을 각각 검증한다. [Keycloak hostname](https://www.keycloak.org/server/hostname), [Argo CD 경로 설정](https://argo-cd.readthedocs.io/en/stable/operator-manual/ingress/#argo-cd-server-and-ui-root-path-v153)

Let's Encrypt는 공인 IP 인증서를 제공하며 유효기간은 160시간, 약 6일이다. 따라서 PC가 꺼져 있어도 AWS에서 갱신되어야 한다. [IP 인증서 공식 안내](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability)

첫 구현은 공식 IP 인증서 발급 절차가 확인된 **Certbot 5.4 이상**을 기준으로 한다. 공개 워커에서 HTTP-01 standalone 방식으로 발급하고 Kubernetes TLS Secret에 반영한다. Cilium은 443만 사용하고 80은 인증서 검증용으로 예약해 포트 충돌을 피한다. 자동 갱신 작업은 공개 워커에 고정한 Kubernetes CronJob으로 구현하는 안을 우선 검증한다. ACME 계정·갱신 상태를 보존하고, 중복 실행을 막고, 전용 ServiceAccount에는 지정 TLS Secret 갱신 권한만 부여한다. 초기 Secret 생성은 bootstrap에서 처리한다. staging 발급 → 신뢰되는 인증서 발급 → Secret 교체 → Gateway 인증서 반영까지 검증한다. [Certbot IP 인증서와 갱신 훅](https://letsencrypt.org/2026/03/11/shorter-certs-certbot.html)

cert-manager는 설치 지원 여부와 IP 인증서 자동화 가능 여부를 구분한다. 채택 버전의 ACME profile·IP SAN·Gateway HTTP-01 solver 호환성을 확인하기 전에는 기본 인증서 발급기로 확정하지 않는다. cert-manager로 전환하면 같은 인증서를 Certbot과 동시에 갱신하지 않는다.

## AWS 인증 연결

현재 WSL의 AWS CLI를 먼저 업데이트한 뒤 개인 계정의 기존 로그인 방식에 맞춰 단기 자격 증명을 사용한다. IAM 사용자·역할로 AWS 콘솔에 접속하는 경우 `aws login`을 우선 검토하고, IAM Identity Center를 사용 중이면 SSO 프로필을 설정한다. 로그인은 사용자의 브라우저에서 진행한다. 비밀번호·액세스 키·토큰을 문서나 채팅에 기록하지 않는다.

업데이트 및 필요한 IAM 권한 설정 후 사용할 명령 예시는 다음과 같다. 아직 실행하지 않았다.

```bash
aws login --profile interview-login
aws configure set region ap-northeast-2 --profile interview-login
aws sts get-caller-identity --profile interview-login
```

`aws login`에는 AWS CLI 2.32.0 이상과 로그인 주체의 적절한 권한이 필요하다. 로그인 권한은 EC2·VPC 자원 생성 권한과 별개다. Terraform의 AWS provider가 해당 로그인 형식을 직접 읽지 못하면 별도 `interview` 프로필에 `credential_process`를 설정해 CLI의 단기 자격 증명을 공급한다. AWS CLI와 Terraform 모두 같은 대상 계정·리전을 사용하는지 확인한다. [AWS 브라우저 로그인](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html)

## 코드 구조와 관리 범위

아래는 후속 구현에서 만들 구조다. 현재 생성된 것은 이 계획 문서뿐이다.

```text
Interview/
  DEPLOYMENT_PLAN.md
  infra/                 # Terraform VPC, EC2, EBS, EIP, 보안 그룹
  inventory/lab/         # Kubespray inventory와 group_vars
  bootstrap/             # 디스크 마운트, Argo CD 초기 설치, 최초 Git 연결
  gitops/platform/       # Rook-Ceph, PostgreSQL, Keycloak, 인증서 갱신
  gitops/apps/           # 이력서, OAuth2 Proxy, Gateway 경로와 접근 정책
  app/                   # 이력서 소스와 Dockerfile
  scripts/               # 사전 점검, 검증, 종료 절차
  evidence/              # 제출용 구성도, 검증 결과, 장애 기록
```

Terraform 상태 파일·실행 계획 파일·SSH 개인키·kubeconfig·OIDC secret·DB 비밀번호는 Git에서 제외한다. 공급자 lock 파일과 Helm values, 버전 목록은 Git으로 관리한다. 초기 Terraform 상태는 실행용 WSL 체크아웃 한 곳에서 관리하고 별도 안전한 백업을 둔다.

Kubespray 버전은 `v2.32.0`을 출발점으로 고정하고 해당 버전의 requirements로 Ansible 가상환경을 만든다. Kubernetes·Cilium·Gateway API 조합을 함께 고정한다. Argo CD는 초기 설치 후 운영 버전·SSO·리소스 설정을 별도로 관리한다. Kubespray 기본 포함 버전을 각 제품의 현재 권장 버전으로 간주하지 않는다. [Kubespray 릴리스](https://github.com/kubernetes-sigs/kubespray/releases/tag/v2.32.0)

Cilium과 Gateway API CRD 등 클러스터 기반 구성은 Kubespray가 관리한다. Argo CD는 앱과 서비스 설정을 관리한다. 동일 리소스를 두 도구가 동시에 변경하지 않는다. Git 원격 저장소와 이미지 레지스트리 위치는 구현 단계에서 정한다. 원격 저장소 생성·push·이미지 공개는 아직 수행하지 않는다.

## 배포 순서와 완료 조건

| 단계 | 작업 | 완료 조건 |
|---|---|---|
| 1 PC 준비 | AWS CLI·kubectl 업데이트, Terraform·Helm·Ansible venv 준비 | 버전 조회 성공, 고정 버전 목록 작성 |
| 2 AWS 인증 | 전용 프로필 로그인, 계정·리전·권한 확인 | CLI와 Terraform의 대상 계정 일치 |
| 3 인프라 코드 | EC2 4대·gp3 105 GiB·IPv4 4개와 보안 그룹 작성 | `fmt`, `validate`, `plan` 통과, 예상 자원·요금 확인 |
| 4 AWS 생성 | 검토된 Terraform plan 적용, bastion SSH 연결 | bastion 경유로 모든 노드 접속, VPC 내부 통신·이미지 다운로드 확인 |
| 5 Kubernetes | Kubespray로 1 Control Plane·2 Worker, Cilium 설치 | 노드 3대 Ready, CoreDNS·Cilium 정상, 노드 간 Pod 통신 성공 |
| 6 공개 진입점 | 고정 IP, Gateway, IP 인증서, 갱신 작업 | 외부 브라우저 HTTPS 정상, 인증서 갱신 후 Gateway 반영 확인 |
| 7 플랫폼 | Argo CD, Rook-Ceph, PostgreSQL, Keycloak 배포 | Git 동기화, PVC 읽기·쓰기, DB 영속성, OIDC 로그인 확인 |
| 8 이력서 | ARM64 이미지, OAuth2 Proxy, service-resume, PVC 연결 | 비로그인 차단, 로그인 후 파일 열람, 로그아웃 확인 |
| 9 제출 검증 | 외부 네트워크 확인, 재시작·롤백, 증거 수집 | 요구사항별 증거와 실제 장애 원인·해결 기록 확보 |
| 10 종료 | 데이터 보존 후 실습 자원 정리 | 실습 EC2·EBS·EIP 등 잔존 자원 확인 |

Terraform 검토 명령은 인프라 코드 작성 후 WSL 실행용 체크아웃에서 사용한다.

```bash
terraform -chdir=infra init
terraform -chdir=infra fmt -check
terraform -chdir=infra validate
terraform -chdir=infra plan -out=lab.tfplan
terraform -chdir=infra show lab.tfplan
```

`plan`은 변경안을 확인하는 단계이고 실제 자원 생성은 `apply` 단계다. 이번 요청에서는 계획 문서까지만 작성한다. [Terraform plan](https://developer.hashicorp.com/terraform/cli/commands/plan)

## 최소 구성의 구현 조건

보안 그룹은 웹 워커의 443과 인증서 검증용 80을 외부에 열고, bastion의 22는 관리 PC 공인 IP 범위로 제한한다. 노드 SSH는 bastion에서만 허용하고 API·etcd·Cilium·Ceph 통신은 필요한 노드 간에 허용한다. Kubernetes API 6443을 인터넷 전체에 열지 않고, 로컬 kubectl은 SSH 터널 또는 bastion 경유 관리 경로를 사용한다. kubeconfig의 접속 주소와 API 인증서 SAN을 맞추며 인증서 검증을 끄지 않는다.

Ceph는 Worker 1의 전용 EBS만 사용한다. MON·MGR·OSD 각 1개, 복제 수 1인 테스트 구성을 적용하고 RBD PVC부터 실습한다. EBS 볼륨 ID로 디스크를 식별해 OS·PostgreSQL 디스크를 잘못 초기화하지 않도록 한다. 저장 노드 장애 시 자동 복구·데이터 이중화를 제공하지 않는다. [Rook 테스트 구성](https://rook.io/docs/rook/latest-release/Getting-Started/example-configurations/)

PostgreSQL은 Worker 2의 별도 5 GiB EBS에 데이터를 보존한다. 초기에는 디스크를 마운트한 뒤 nodeAffinity가 있는 정적 local PV로 연결해, 단일 실습 DB 때문에 클라우드 CSI 구성을 늘리지 않는다. 이 PV는 해당 워커에 종속된다. Keycloak은 단일 replica와 PostgreSQL을 사용하고 메모리 한도를 우선 2 GiB로 잡는다. [Keycloak 컨테이너 메모리](https://www.keycloak.org/server/containers)

이력서 Pod에는 ServiceAccount `service-resume`을 지정한다. 이름은 애플리케이션 이름이 아니라 Kubernetes 계정 이름이다. API 호출이 필요 없으면 토큰 자동 마운트를 끄고, 필요한 경우에도 읽기 권한만 제한적으로 부여한다. 이 계정의 쓰기 권한 제한과 관리자에 의한 Deployment 삭제 방지는 다른 요구이므로 제출 요구 범위를 분리해 확인한다. 이력서 파일은 초기 적재 후 앱에 읽기 전용으로 마운트한다.

OIDC 연동은 브라우저 접속뿐 아니라 OAuth2 Proxy·Argo CD Pod에서 외부 issuer 주소로 접근 가능한지도 검사한다. EIP를 통한 내부 재진입이 실패하면 issuer 검증을 유지한 채 지원되는 내부 backchannel 설정을 적용하거나 네트워크 경로를 수정한다. 인증 루프·잘못된 redirect URI·쿠키 경로 충돌을 해결한 뒤 면접관용 계정을 발급한다.

## 검증과 제출 자료

- 휴대폰 테더링 등 별도 외부 네트워크에서 `https://<PUBLIC_IP>/` 접속, 로그인, 이력서 열람, 로그아웃을 확인한다.
- 이력서 열람 계정과 Argo CD 관리자 권한이 분리되는지 확인한다. Keycloak 관리자 계정은 면접관용으로 공유하지 않는다.
- `kubectl get nodes`, Pod 상태, Cilium 상태, Argo CD Sync·Health 상태를 기록한다. Ceph는 단일 복제에 따른 상태를 숨기지 않고 해석한다.
- PVC 데이터가 앱 Pod 재생성 후에도 남는지, PostgreSQL 재시작 후 사용자·Realm 설정이 남는지 확인한다.
- 인증서 갱신과 Secret 교체 후 외부에서 보이는 인증서가 바뀌는지 확인한다. 2주 실습 동안 인증서가 한 번 이상 갱신되어야 한다.
- `service-resume`의 ServiceAccount 연결과 허용·거부되는 API 작업을 검사한다. 파일 이름·본문 등 비공개 이력서 원문은 공통 로그에 넣지 않는다.
- Git 변경부터 ARM64 이미지 발행·manifest 변경·Argo CD 동기화까지 한 번 재현하고 이전 이미지로 롤백한다.
- 구성도, 실행 버전, 비용 가정, 실제 장애의 증상·원인·조치·재검증을 제출 자료로 남긴다. 아직 겪지 않은 장애를 실제 사례처럼 작성하지 않는다.

## 2주 사용과 종료

첫 구축은 PC 준비·인프라 코드, 클러스터 설치, HTTPS·인증, 앱·검증 순서로 진행한다. 실제 서버를 만든 시점부터 비용과 14일 사용 기간을 계산한다. 도구 준비와 코드 작성 중에는 EC2를 먼저 켜둘 필요가 없다.

실습 종료 시 이력서 원본·DB 백업·제출 자료를 먼저 확보한다. GitOps 자동 동기화와 인증서 갱신 작업을 정리하고, Kubernetes 리소스의 보존 정책·finalizer를 확인한 뒤 Terraform 삭제 계획을 검토한다. 그다음 실습 자원을 삭제하고 EC2·EBS·EIP 잔존 여부를 확인한다. EC2 중지만으로 EBS와 Elastic IP 비용이 없어지지 않는다.

지금 시작할 다음 작업은 **WSL 배포 도구 업데이트·설치 → AWS 프로필 로그인 → Terraform 코드 작성과 plan 확인**이다. 계정 비밀번호나 액세스 키를 전달할 필요는 없다.
