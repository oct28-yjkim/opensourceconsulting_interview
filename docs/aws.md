# AWS 설치와 확인

대상은 `codex/aws-kubespray` 브랜치다. Windows 안의 **WSL Ubuntu x86_64**에서 실행한다. EC2는 ARM64지만 PC 도구 설치 스크립트는 amd64용이다. 아래 1~7단계는 새 환경 기준이며, 이미 설치된 환경은 마지막의 ‘기존 환경’을 따른다.

## 1. 실행 위치와 AWS 인증 확인

현재 PC의 실행 위치는 다음과 같다.

```bash
cd /home/yjkim/work/opensourceconsulting_interview-aws
git branch --show-current
aws --version
aws sts get-caller-identity
```

완료 기준: 브랜치는 `codex/aws-kubespray`, AWS CLI 인증은 설치할 계정이다. 계정 출력은 공개 문서에 붙이지 않는다. AWS 인증정보는 PC에서만 사용하며 EC2에 복사하지 않는다.

새 PC라면 먼저 WSL Ubuntu에 `git`, `curl`, `unzip`, `python3-venv`, `python3-yaml`, `rsync`, OpenSSH 클라이언트와 AWS CLI를 준비한다. 저장소는 WSL 파일시스템에 받는다. `/mnt/c` 아래 복사본에서 Terraform을 실행하지 않는다.

```bash
mkdir -p ~/work
git clone --branch codex/aws-kubespray https://github.com/oct28-yjkim/opensourceconsulting_interview.git ~/work/opensourceconsulting_interview-aws
cd ~/work/opensourceconsulting_interview-aws
export AWS_DEFAULT_REGION=ap-northeast-2
```

인증된 AWS 프로필 또는 임시 자격증명이 필요하다. 현재 PC의 Windows DPAPI 저장본을 사용하는 경우 `scripts/aws-session.ps1`이 인증정보를 복호화해 `-WslArguments`로 실행한 WSL 프로세스에만 전달한다. 새 키를 준비할 때도 채팅·Git에 입력하지 않는다. 이 보조 스크립트는 AWS CLI 설치나 권한 부여를 대신하지 않는다.

현재 PC에 저장해 둔 DPAPI 파일로 인증된 셸을 열려면 **Windows PowerShell**에서 실행한다. 새 PC는 자신의 자격증명 파일 위치를 사용한다.

```powershell
$awsSession = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview-aws\scripts\aws-session.ps1'
$credentialFile = "$env:USERPROFILE\Documents\ChatGPT\Interview\.local\aws-credentials.dpapi"
& $awsSession -CredentialFile $credentialFile -WslArguments @('-d', 'Ubuntu', '--cd', '/home/yjkim/work/opensourceconsulting_interview-aws', '--', 'bash')
```

이후 열린 WSL 셸에서 `aws sts get-caller-identity`를 확인하고 나머지 단계를 진행한다. 저장본이 없으면 이 명령은 중단된다.

## 2. 사전 검사와 도구 준비

```bash
bash scripts/aws-preflight.sh
bash scripts/aws-prepare.sh
export PATH="$PWD/.tools/bin:$PATH"
.venv/bin/python scripts/aws-images.py
```

| 실행 파일 | 하는 일 | 완료 기준 |
|---|---|---|
| `aws-preflight.sh` | 계정·vCPU quota·AMI·인스턴스 제공 여부·단가 조회 | `.local/aws-preflight/` 생성, quota가 필요한 8vCPU 이상인지 확인 |
| `aws-prepare.sh` → `setup-wsl.sh` | 고정 버전 도구·Python 환경·SSH 키·Terraform 초기화 | Terraform validate 성공 |
| `aws-images.py` | 컨테이너 이미지의 ARM64 지원과 일부 다운로드 해시 검사 | `.local/image-preflight/images.json` 생성 |

이 단계는 EC2를 생성하지 않는다. 이미지 사전 검사가 빠지면 `aws-apply.sh`가 중단된다. preflight의 14일 견적에는 세금·트래픽·추가 백업이 빠져 있고 IPv4 단가는 코드의 가정값이므로 청구액 보장은 아니다.

## 3. 생성 계획 검토 후 적용

```bash
bash scripts/aws-plan.sh
.tools/bin/terraform -chdir=infra show ../.local/aws.tfplan
```

`aws-plan.sh`는 현재 관리자 공인 IP /32, AMI, SSH 공개키 등을 `infra/deployment.auto.tfvars.json`에 기록하고 새 설치 계획을 만든다. **기존 환경의 일반 변경에는 사용하지 않는다.** 생성만 허용하는 검사와 4대 EC2·20GiB 데이터 EBS 1개·EIP 2개 검사가 있기 때문이다.

계획의 계정·서울 리전·관리자 IP·인스턴스 수·디스크를 확인한 다음 실행한다. 이 명령부터 유료 자원이 생성된다.

```bash
bash scripts/aws-apply.sh
```

완료 기준: EC2 4대가 status OK이고 `.local/terraform-output.json`이 생성된다. 상태 파일 `infra/terraform.tfstate`와 `.local/interview-aws` 개인키를 보존한다. 다른 체크아웃에서 새 state로 같은 환경을 관리하지 않는다.

## 4. Kubernetes 설치와 주소 연결

```bash
bash scripts/aws-cluster.sh
```

`aws-render.py`가 Terraform 출력으로 `inventory/aws/hosts.yaml`, `.local/ssh_config`, `.local/aws-lab.json`을 생성한다. Kubespray는 WSL에서 Bastion을 경유해 cp1·worker1·worker2에 Kubernetes와 Cilium을 설치한다. 아직 Argo CD 서비스 설치 단계는 아니다.

완료 기준: Ansible에서 unreachable·failed가 없고 아래 상태 조회에서 세 노드가 Ready다.

```bash
ssh -F .local/ssh_config cp1 'sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes'
```

다음 파일의 주소를 `.local/terraform-output.json`의 **새 worker1 공인 IP** 및 사설 IP와 맞춘다. 현재 저장된 `52.79.136.74`는 기존 환경 값이며 재생성 시 보장되지 않는다.

| 파일 | 확인할 값 |
|---|---|
| `gitops/aws/platform-values.yaml` | `baseURL`, `edgeIP`, ACME 설정 |
| `gitops/aws/bootstrap-values.yaml` | 환경 주소·브랜치·플랫폼과 이력서 경로 |
| `gitops/aws/resume/resources.yaml` | OIDC issuer·콜백·인증서/호스트 연결 설정 |

```bash
rg -n '52\.79\.136\.74|10\.42\.10\.' gitops/aws
```

주소 변경은 Git에 commit·push한 뒤 계속한다. Argo CD는 PC의 미커밋 파일이 아닌 원격 브랜치를 읽는다. `aws-stage.py`는 Terraform과 `baseURL`·`edgeIP`가 다르면 중단하지만 모든 URL을 자동 교체하지는 않는다.

## 5. Bastion 실행 환경 준비

```bash
bash scripts/aws-runtime.sh
```

`aws-stage.py`가 `.local/payload`를 만들고 `aws/bootstrap.yml`이 SSH 신뢰·kubeconfig·RBD 모듈·관리 도구를 준비한다. 소스는 Bastion `/opt/interview`에 복사한다. `bootstrap-user.sh`가 Python 환경과 kubectl을 준비하고 클러스터 상태를 점검한다. `cleanup-runtime.py`는 목록에 지정한 구형 설치 코드만 정리한다.

완료 기준: Bastion의 클러스터 단계 검사가 PASS다. 이 단계는 아직 플랫폼 앱을 설치하지 않는다. `aws-management-prepare.sh`는 Bastion만 준비하는 보조 명령이며 이 전체 단계를 대체하지 않는다.

## 6. Argo CD와 서비스 자동 설치

```bash
bash scripts/aws-lab.sh bootstrap
```

`vagrant/payload/platform/install.py`가 EC2 EBS 볼륨 ID와 실제 디스크를 대조하고 시간 동기화를 확인한다. Secret·TLS·Argo CD·AppProject를 준비한 뒤 상위 `lab` 앱을 등록한다. TLS Secret이 없는 첫 설치에서는 `aws/certificates.py --bootstrap`으로 공인 IP 인증서를 발급한다. TCP 80의 ACME 검증이 가능해야 한다.

이후 Argo CD가 `platform → resume`을 설치한다. 완료 기준은 세 Application의 Synced·Healthy 및 Sync/Hook 성공, 마지막 전체 기능 검사의 PASS다. [wave와 준비 조건](architecture.md#gitops-설치-순서)을 참고한다. 새 PVC에는 공개 샘플 HTML만 넣고 기존 HTML·PDF는 보존한다.

인증서 발급이 실패했다면 80 포트·ACME Job 로그·TLS Secret 상태를 먼저 확인한다. 빈 Secret만 남은 경우 bootstrap 반복만으로 재발급되지 않을 수 있다. 갱신 CronJob이 있으면 `bash scripts/aws-lab.sh certificates`로 발급을 다시 수행한 뒤 bootstrap을 재실행한다.

## 7. 접속과 결과 확인

```bash
bash scripts/aws-lab.sh status
bash scripts/aws-lab.sh verify --deep
.venv/bin/python scripts/aws-external-check.py
```

상태·로그인·권한·그래프와 외부 TLS·관리 경로 차단을 검사한다. `verify --deep`은 로그인 세션·로컬 port-forward와 임시 네트워크 검사 Job을 사용한다. 기존 서비스의 재설치·Pod 재시작은 수행하지 않는다. 외부 검사는 `.local/external-check.json`에 결과를 남긴다.

기존 환경의 이력서는 `https://52.79.136.74/`, Argo CD는 같은 주소의 `/argocd/`다. 새 환경은 4단계의 IP를 사용한다. 비밀번호는 Bastion `/home/ubuntu/.local/share/interview-lab/web/web-access.json`에 보관한다. 이력서는 `viewer`, Argo CD SSO는 `operator`로 접속한다. viewer 세션이 재사용되면 로그아웃한 뒤 operator로 다시 로그인한다. Pod 로그는 platform 또는 resume 앱의 리소스 트리에서 **Pod → LOGS**로 연다.

관리 화면은 각각 별도 WSL 터미널에서 터널을 유지하며 연다.

```bash
bash scripts/aws-lab.sh ceph-tunnel
# PC 브라우저: http://127.0.0.1:17000/ceph-dashboard/
```

```bash
bash scripts/aws-lab.sh keycloak-tunnel
# PC 브라우저: http://127.0.0.1:18081/auth/admin/master/console/
```

Keycloak 관리 화면은 localhost의 Secure-cookie 처리를 지원하는 Chrome/Edge를 기준으로 한다. Ceph·Keycloak 관리 API·Prometheus는 공인 주소에 직접 공개하지 않는다.

## 기존 환경: 갱신·점검·유지보수

| 목적 | 명령 | 영향 |
|---|---|---|
| 실행 코드 갱신 | `bash scripts/aws-sync-runtime.sh` | Bastion 코드 복사·구형 코드 정리. 개인 state·content 보존 |
| bootstrap 재실행 | `bash scripts/aws-lab.sh bootstrap` | 기존 Secret·PVC 재사용, Argo CD 준비 및 검증 |
| 상태·기능 확인 | `bash scripts/aws-lab.sh verify --deep` | 임시 검사 Job 사용, 기존 서비스 재설치·재시작 없음 |
| 인프라 차이 확인 | `.tools/bin/terraform -chdir=infra plan` | AWS 조회와 계획 생성. apply는 별도 검토 |
| 인증서 갱신 검사 | `bash scripts/aws-lab.sh certificates` | ACME Job 실행, 필요 시 TLS Secret 변경 |
| 워커 재부팅 | `bash scripts/aws-maintenance.sh worker2` | drain·RBD 해제 확인·EC2 재부팅·uncordon. 서비스 중단 가능 |

GitOps YAML 변경은 `codex/aws-kubespray`에 반영한다. 기존 환경의 코드 갱신에 Terraform apply나 Kubespray 전체 재설치는 필요하지 않다. `aws-code-check.sh`는 준비된 inventory·Terraform 출력·Python 의존성이 필요한 로컬 검사다. 첫 clone 직후 실행하는 설치 명령이 아니다.

개인 파일 게시에는 Bastion `/opt/interview/resume/content/index.html`, 선택한 PDF와 `selection.json`을 준비한 뒤 `resume-publish`를 사용한다. `selection.json`의 `pdf`가 true일 때 PDF를 게시한다. 기존 파일을 백업하고 교체하므로 일반 설치 단계에 넣지 않는다. 자동 seed는 공개 HTML만 초기화한다.

`aws/verify-persistence.py`는 DB 논리 백업·임시 DB 복원·Pod 재생성을 수행한다. `verify-network.py`, `verify-seed.py`는 임시 Pod/Job을 만든다. 이름에 verify가 있어도 모두 조회 전용은 아니므로 [점검과 문제 해결 순서](code-reading.md)을 확인한다. `recover-cni`는 API 초기화 후 Cilium 설치 전에 실패한 경우에만 사용한다.

## 인증서·데이터 보존과 종료

인증서는 worker1의 hostNetwork Job과 `acme-renewer` CronJob이 갱신한다. 실행 주기는 UTC `17 */6 * * *`이며 한국 시간 03:17·09:17·15:17·21:17이다. PC를 끄더라도 클러스터에서 계속 실행된다. `/var/lib/interview-acme`는 ACME state이며 별도 보존한다.

종료 전 Terraform state·SSH 키·Bastion 계정 state·Keycloak DB 백업·실제 이력서·ACME state를 보호해 보관한다. `ExpiresOn` 태그는 자동 종료 예약이 아니다. EC2를 중지해도 EBS·EIP 비용은 남는다. 삭제는 `terraform plan -destroy`로 대상을 검토하는 별도 작업이며, 데이터 EBS의 `prevent_destroy`가 전체 삭제를 막을 수 있다. 이 설치 절차에는 데이터 삭제 명령을 포함하지 않는다.
