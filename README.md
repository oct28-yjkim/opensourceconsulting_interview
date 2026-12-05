# Kubernetes 이력서 서비스

Keycloak으로 로그인한 사용자가 이력서를 조회하는 실습 환경입니다. Kubespray가 Kubernetes·Cilium을 설치하고, Argo CD가 플랫폼과 이력서 서비스를 순서대로 배포합니다. PostgreSQL·이력서·Prometheus 데이터는 Rook Ceph에 저장합니다.

`main` 하나에서 Vagrant와 AWS를 선택합니다. **모든 명령은 저장소 루트의 Bash에서 실행합니다.** Windows PC에서는 WSL Ubuntu 터미널을 사용합니다.

## 시작하기

```bash
git clone https://github.com/oct28-yjkim/opensourceconsulting_interview.git
cd opensourceconsulting_interview
./scripts/lab.sh help
```

| 목적 | 읽을 문서 |
|---|---|
| PC에서 새로 설치 | [Vagrant 설치](docs/vagrant.md) |
| AWS에서 새로 설치 | [AWS 설치](docs/aws.md) |
| 서버·통신·계정 구조 이해 | [구성도](docs/architecture.md) |
| 명령이 어떤 순서로 실행되는지 이해 | [실행 흐름](docs/code-reading.md) |

## 설정을 수정할 위치

```text
common/
  inventory/             Kubernetes·Cilium 공통 기본값
  bootstrap/             Secret·TLS·Argo CD 준비와 공통 검사
environments/
  vagrant/               VM 사양·provisioning·환경 값
  aws/                   Terraform·AWS 준비·환경 값
gitops/
  bootstrap/             lab → platform → resume 순서
  platform/              Ceph·PostgreSQL·Keycloak·Prometheus
  resume/                웹·로그인 프록시·초기 샘플
scripts/                 Bash 실행 창구·조립·로컬 검사
tests/                   설정 경계와 검사 동작의 회귀 검사
.local/{vagrant,aws}/     생성된 접속 정보·키·상태·개인 콘텐츠 (Git 제외)
```

Kubernetes 기본값은 `common/inventory`, 환경 차이는 `environments/환경/inventory`에 둡니다. 명령은 **공통 inventory → 환경 inventory → 생성된 hosts** 순서로 읽습니다. Cilium의 중첩 설정은 `combine(recursive=True)`로 합칩니다.

웹 주소·TLS·관리 화면 공개 여부는 `environments/환경/values.yaml` 한 곳에서 변경합니다. Bootstrap·platform·resume이 같은 파일을 읽습니다. AWS의 실제 IP와 접속 목록은 Terraform 출력에서 생성하며, 생성기가 추적 중인 설정을 덮어쓰지 않습니다.

## 자주 쓰는 명령

```bash
./scripts/lab.sh vagrant status        # VM 상태
./scripts/lab.sh vagrant check         # Kubernetes·서비스 상태
./scripts/lab.sh aws check --deep      # 상태 + 로그인·권한·그래프 검사
./scripts/lab.sh aws ssh               # Bastion 접속
./scripts/lab.sh check                 # 로컬 소스 검사, 클러스터 변경 없음
```

`cluster`는 Kubernetes 설치까지, `bootstrap`은 Argo CD 설치와 자동 앱 배포 완료까지 수행합니다. GitOps 설정 변경은 Git에 커밋하고 `main`에 push하면 자동 적용됩니다. Bootstrap Python 변경은 `sync`로 전달한 다음 필요한 명령을 다시 실행합니다.

## 데이터와 계정

처음에는 샘플 이력서를 넣습니다. 실제 파일은 `.local/환경/resume-content/`에 두고 `publish`로 게시합니다. 일반 Sync는 기존 이력서를 교체하지 않습니다. 비밀번호는 `access` 명령으로 `.local/환경/access/web-access.json`에 받습니다.

이 구성은 면접 실습용입니다. Control Plane과 Ceph OSD가 각각 하나이므로 고가용성을 제공하지 않습니다. PVC·StorageClass·Ceph 삭제 보호와 `Retain`은 실수에 의한 삭제를 줄이며, 별도 백업을 대신하지 않습니다.
