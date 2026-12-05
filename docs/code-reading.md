# 명령을 따라 실행 흐름 읽기

`./scripts/lab.sh`가 환경과 명령을 분기합니다. **직접 실행하는 명령 → 자동 처리 → 완료 결과** 순서로 읽습니다. 사전 준비와 전체 설치 절차는 [Vagrant](vagrant.md)·[AWS](aws.md) 문서를 따릅니다. 모든 예시는 저장소 루트의 Bash 기준입니다.

## 1. 서버를 준비한다

Vagrant에서는 다음 두 명령을 직접 실행합니다.

```bash
./scripts/lab.sh vagrant prepare
./scripts/lab.sh vagrant up
```

`prepare`는 PC의 도구를 설치합니다. `up`은 `environments/vagrant/run.sh`에서 `lab.json`과 `Vagrantfile`을 기존 실행 폴더로 복사한 뒤 Vagrant를 실행합니다. Vagrant는 VM을 시작하고 `provision/common.sh` → 시간 동기화 → Bastion 소스 복사 → `provision/bastion.sh` 순서로 준비합니다. Bastion의 `setup-kubespray.sh`는 지정한 Kubespray commit과 Python 패키지를 준비합니다.

AWS에서는 서버 준비가 계획과 적용으로 나뉩니다.

```bash
./scripts/lab.sh aws preflight
./scripts/lab.sh aws prepare
./scripts/lab.sh aws images
./scripts/lab.sh aws plan
./scripts/lab.sh aws apply
```

`preflight`는 계정·한도·AMI를 조회하고, `images`는 ARM64 지원을 확인합니다. `plan`은 관리자 IP와 공개키로 Terraform 계획을 만들며 `apply`가 실제 자원을 생성합니다. 입력값과 state, 계획은 `.local/aws`에 남습니다. 여기까지 앱 설치는 없습니다.

## 2. Kubernetes를 설치한다

```bash
./scripts/lab.sh vagrant cluster
# 또는
./scripts/lab.sh aws cluster
./scripts/lab.sh aws runtime
```

자동 처리 순서는 다음과 같습니다.

1. Vagrant는 `lab.json`, AWS는 Terraform 출력에서 실제 hosts를 만듭니다.
2. Ansible이 `common/inventory/hosts.yml` → 환경의 `inventory/hosts.yml` → 생성된 hosts 순서로 읽습니다.
3. 공통 설정에 환경 차이를 덮어씁니다. AWS는 Cilium Envoy의 80/443 바인딩 권한을 추가합니다.
4. SSH 확인 후 Kubespray `cluster.yml`을 실행합니다.
5. Bastion에서 kubectl을 사용할 수 있도록 준비합니다. AWS는 별도 `runtime` 명령이 이 작업을 수행합니다.

공통 설정은 `common/inventory/group_vars/k8s_cluster.yml`, 환경 차이는 `environments/환경/inventory`에서 수정합니다. Cilium 중첩 값은 `combine(recursive=True)`로 병합합니다. 생성된 hosts는 직접 편집하지 않습니다. 완료 결과는 Kubernetes 노드 3대의 `Ready` 상태입니다.

## 3. Argo CD에 배포를 넘긴다

```bash
./scripts/lab.sh vagrant bootstrap
# 또는
./scripts/lab.sh aws bootstrap
```

PC에서 `scripts/stage.py`가 공통 bootstrap과 해당 환경 설정을 조립하고 Bastion으로 보냅니다. `common/bootstrap/platform/install.py`가 Bastion에서 다음 순서로 실행됩니다.

1. worker1 전용 디스크의 크기·고유 식별자·기존 marker를 확인합니다.
2. PostgreSQL이 이미 있으면 `postgres-data-ceph`를 사용하는지 확인합니다.
3. 최초 설치는 비밀번호를 생성하고 재실행은 기존 값을 재사용합니다. Vagrant 로컬 CA 또는 AWS 공인 TLS를 준비합니다.
4. Argo CD·AppProject·최상위 `lab` Application을 만듭니다.
5. 자동 배포 완료를 기다리고 접속 정보를 비공개 파일에 기록합니다.

이후 앱 배포는 Git의 `gitops/bootstrap/templates/applications.yaml`을 읽은 Argo CD가 제어합니다.

## 4. 자동 Sync 순서를 확인한다

```text
lab
 ├─ wave 10: platform — Healthy·Synced·Sync 성공까지 대기
 │   0 Rook·CSI
 │  10 Ceph
 │  20 Pool·StorageClass
 │  25 DB PVC·Gateway·AWS ACME
 │  30 PostgreSQL
 │  40 Keycloak
 │  45/50 로그인 설정 코드·Job
 │  60 Prometheus
 │  65/70 Dashboard 설정 코드·Job
 └─ wave 20: resume
    -10 계정·PVC·설정·초기 콘텐츠
     -5 빈 PVC에만 초기 콘텐츠 복사
      0 웹·로그인 프록시·Route
```

같은 wave의 리소스는 함께 적용됩니다. wave만으로 준비 완료를 보장하지 않으므로 `common/bootstrap/platform/health.yaml`에서 Application·Ceph·Gateway 등의 정상 상태를 정의합니다. 설정 Job이 실패하면 이후 wave를 진행하지 않습니다.

수정한 GitOps 파일을 `main`에 push하면 자동 Sync가 수행됩니다. 주소·TLS·관리 화면 공개 범위는 `environments/환경/values.yaml`에서 바꾸며 부모와 두 자식 차트가 함께 읽습니다. 부모가 추가로 전달하는 값은 검사한 Ceph 디스크 경로입니다.

## 5. 개인 파일은 별도로 게시한다

```bash
mkdir -p .local/vagrant/resume-content
# index.html, 선택적으로 resume.pdf를 복사한다.
./scripts/lab.sh vagrant publish
```

AWS는 `vagrant`를 `aws`로 바꿉니다. 자동 처리: 개인 파일 전송 → 기존 파일 백업 → 임시 쓰기 Job으로 PVC 교체 → 해시·로그인 후 조회 검사. 일반 Sync의 seed Job은 기존 파일이 있으면 보존합니다. 웹 Pod 자체에는 쓰기 권한이 없습니다.

## 6. 점검과 수정 범위를 구분한다

| 직접 실행 | 자동 처리 | 서비스 변경 |
|---|---|---|
| `lab.sh check` | 구문·렌더링·inventory·Terraform mock 검사 | 없음 |
| `lab.sh 환경 check` | 노드·Ceph·PVC·앱 상태 조회 | 없음 |
| `lab.sh 환경 check --deep` | 상태 + 실제 로그인·권한·Prometheus 검사 | 임시 검사 Job 생성/삭제 |
| `lab.sh 환경 sync` | Bastion의 실행 소스 갱신 | 코드 갱신, 앱 설치 없음 |
| `lab.sh 환경 bootstrap` | Secret·TLS·Argo CD 준비 및 앱 배포 | 있음 |
| GitOps 수정 후 `git push origin main` | Argo CD 자동 Sync | 있음 |

명령이 실패하면 해당 단계의 로그를 확인합니다. 아래 중 해당 환경의 명령으로 Bastion에 접속합니다.

```bash
./scripts/lab.sh vagrant ssh bastion
# 또는
./scripts/lab.sh aws ssh
```

Bastion에서는 다음 명령으로 상태를 확인합니다.

```bash
kubectl get nodes
kubectl -n argocd get applications
kubectl -n rook-ceph get cephcluster,pods
kubectl -n keycloak get pods,pvc
kubectl -n resume get pods,pvc
```

자세한 실행 옵션은 해당 스크립트 상단의 역할·입출력 설명과 `case` 분기를 읽습니다. VM·EC2를 다시 만들기 전에 실패한 단계의 로그를 확인합니다.
