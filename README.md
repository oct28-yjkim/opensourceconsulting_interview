# Kubernetes 이력서 서비스

Keycloak으로 로그인한 사용자가 이력서 HTML과 PDF를 열람하는 서비스입니다. `main`의 공통 설정으로 Vagrant와 AWS 환경을 구성합니다.

[구축 설명서 PDF · 4쪽](docs/k8s-resume-vagrant-aws.pdf)

## 구성

| 역할 | 구성 요소 |
|---|---|
| 서버·클러스터 | Vagrant 또는 Terraform, Kubespray, Kubernetes |
| HTTPS·인증 | Cilium Gateway, Keycloak, OAuth2 Proxy |
| 배포 | Argo CD: platform 준비 후 resume 배포 |
| 데이터·모니터링 | PostgreSQL, Rook Ceph RBD, Prometheus |

Bastion 1대와 Kubernetes 노드 3대(Control Plane 1대·Worker 2대)를 사용합니다. 이력서 파일·PostgreSQL·Prometheus 데이터는 Ceph에 저장합니다. 자세한 연결 관계는 [구성도](docs/architecture.md)에 있습니다.

## 접속

| 환경 | 이력서 | Argo CD |
|---|---|---|
| Vagrant | [이력서 열기](https://192.168.56.11:8443/) | [배포 화면](https://192.168.56.11:8443/argocd/) |
| AWS | [이력서 열기](https://15.164.106.100/) | [배포 화면](https://15.164.106.100/argocd/) |

이력서는 `viewer`, Argo CD의 Keycloak 로그인은 `operator` 계정을 사용합니다. 비밀번호는 별도로 전달합니다. Vagrant는 현재 PC의 host-only 네트워크에서 접속하며, AWS 관리 화면의 SSH 터널은 [AWS 접속 안내](docs/aws.md#5-접속과-게시)를 따릅니다.

## 설치와 실행 흐름

Windows에서는 WSL Ubuntu를 사용합니다. 소스는 Linux 파일시스템의 `~/work` 아래에 두고, 모든 명령은 저장소 루트의 Bash에서 실행합니다.

```bash
mkdir -p ~/work
cd ~/work
git clone https://github.com/oct28-yjkim/opensourceconsulting_interview.git
cd opensourceconsulting_interview
```

| 목적 | 문서 |
|---|---|
| PC에 설치·접속·게시 | [Vagrant 설치와 운영](docs/vagrant.md) |
| AWS에 설치·접속·게시 | [AWS 설치와 운영](docs/aws.md) |
| 서버·통신·계정 구조 이해 | [구성과 접근 경로](docs/architecture.md) |
| 명령 이후 자동 처리 순서 이해 | [실행 흐름](docs/code-reading.md) |

단일 Control Plane·Ceph OSD를 사용하는 면접 실습용 구성으로 고가용성을 제공하지 않습니다.
