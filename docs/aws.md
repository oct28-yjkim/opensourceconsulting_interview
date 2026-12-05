# AWS 설치와 확인

대상은 `codex/aws-kubespray` 브랜치다. Windows 안의 **WSL Ubuntu x86_64**에서 실행한다. EC2는 ARM64지만 PC 도구 설치 스크립트는 amd64용이다. 아래 1~7단계는 새 환경 기준이며, 이미 설치된 환경은 마지막의 ‘기존 환경’을 따른다.

**직접 실행**은 사용자가 입력할 명령이고, **자동 진행**은 그 명령 내부에서 호출되는 작업이다. 한 단계가 성공한 뒤 다음 직접 단계로 넘어간다. 자동 진행에 적힌 내부 스크립트를 다시 실행하지 않는다.

## 1. 실행 위치와 AWS 인증 확인

**직접 준비:** WSL·PC 도구·소스·AWS 인증을 준비한다. 아래 조회 명령이나 인증 전달 도구가 EC2 설치를 시작하지는 않는다.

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

**직접 실행 2-1 — WSL에서 사전 조회**

```bash
bash scripts/aws-preflight.sh
```

**자동 진행:** 계정·vCPU quota·최신 조건에 맞는 AMI·인스턴스 제공 여부·단가를 조회하고 `.local/aws-preflight/`에 저장한다. **완료 확인:** 출력된 quota가 필요한 8vCPU 이상인지 직접 확인한다.

**직접 실행 2-2 — 도구 준비**

```bash
bash scripts/aws-prepare.sh
export PATH="$PWD/.tools/bin:$PATH"
```

**자동 진행:** 내부에서 `setup-wsl.sh`를 호출해 고정 버전 도구·Python 환경을 설치한 뒤 SSH 키 준비 → Terraform init·fmt·validate를 수행한다. **완료 기준:** validate 성공. 실패하면 `.local/setup.log`와 `.local/terraform-init.log`를 확인한다.

**직접 실행 2-3 — 이미지 검사**

```bash
.venv/bin/python scripts/aws-images.py
```

**자동 진행:** 컨테이너 이미지의 ARM64 지원과 일부 다운로드 해시를 검사한다. **완료 기준:** 모든 이미지 검사 성공 후 `.local/image-preflight/images.json` 생성. 다음 3단계는 직접 시작한다.

이 단계는 EC2를 생성하지 않는다. 이미지 사전 검사가 빠지면 `aws-apply.sh`가 중단된다. preflight의 14일 견적에는 세금·트래픽·추가 백업이 빠져 있고 IPv4 단가는 코드의 가정값이므로 청구액 보장은 아니다.

## 3. 생성 계획 검토 후 적용

**직접 실행 3-1 — 계획 생성 후 내용 검토**

```bash
bash scripts/aws-plan.sh
.tools/bin/terraform -chdir=infra show ../.local/aws.tfplan
```

**자동 진행:** `aws-plan.sh`가 현재 관리자 공인 IP /32·AMI·SSH 공개키를 tfvars에 기록 → Terraform validate·plan → 계획의 생성 작업과 자원 수 검사를 수행한다. 새 환경의 생성 계획용이며 기존 환경 변경에 사용하지 않는다. 이 명령이 apply를 호출하지는 않는다.

**직접 검토:** 계획의 계정·서울 리전·관리자 IP와 EC2 4대·전용 20GiB EBS 1개·EIP 2개를 확인한다. 입력값은 `infra/deployment.auto.tfvars.json`, 계획은 `.local/aws.tfplan`이다. 맞으면 다음 명령을 직접 실행한다.

**직접 실행 3-2 — 검토한 계획 적용. 여기부터 유료 자원 생성**

```bash
bash scripts/aws-apply.sh
```

**자동 진행:** 계획·이미지 검사 파일 존재 확인 → Terraform apply → `.local/terraform-output.json`과 instance ID 저장 → EC2 status OK 대기. Kubernetes 설치는 시작하지 않는다.

**완료 기준:** EC2 4대가 status OK이고 Terraform 출력이 생성된다. 실패하면 `.local/terraform-apply.log`와 EC2 상태를 확인한다. state `infra/terraform.tfstate`와 `.local/interview-aws` 개인키를 보존하고 4단계로 넘어간다. 다른 체크아웃의 새 state로 같은 환경을 관리하지 않는다.

## 4. Kubernetes 설치와 주소 연결

**직접 실행 4-1 — WSL에서 클러스터 설치**

```bash
bash scripts/aws-cluster.sh
```

**자동 진행 — PC의 설치 도구가 수행**

1. `aws-render.py`가 Terraform 출력으로 inventory·SSH 접속 설정·실행값을 생성한다.
2. Bastion의 cloud-init 완료를 기다리고 노드에 Ansible ping을 수행한다.
3. WSL에서 Bastion을 경유해 Kubespray를 실행하고 Kubernetes·Cilium을 설치한다.

생성 위치는 `inventory/aws/hosts.yaml`, `.local/ssh_config`, `.local/aws-lab.json`이다. 이 명령은 **Kubernetes 설치에서 종료**한다. 다음의 runtime 준비나 Argo CD bootstrap을 자동 호출하지 않는다.

**완료 확인:** Ansible에서 unreachable·failed가 없고 아래 조회에서 세 노드가 Ready다. 실패하면 `.local/cluster-install.log`에서 처음 실패한 작업을 확인한다.

```bash
ssh -F .local/ssh_config cp1 'sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes'
```

**직접 작업 4-2 — 새 주소를 Git에 반영**

다음 파일의 주소를 `.local/terraform-output.json`의 **새 worker1 공인 IP** 및 사설 IP와 맞춘다. 주소 수정은 자동화되어 있지 않다. 현재 저장된 `52.79.136.74`는 기존 환경 값이며 재생성 시 보장되지 않는다.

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

**직접 실행 — WSL. 4단계의 주소 수정·원격 Git 반영 후 진행**

```bash
bash scripts/aws-runtime.sh
```

**자동 진행 — 내부 호출 순서**

| 자동 단계 | 실행 위치 | 수행하는 일 |
|---|---|---|
| 5-1 | WSL | `aws-stage.py`로 주소 일치 검사·`.local/payload` 조립, Python 문법 검사 |
| 5-2 | Bastion·노드 | Ansible로 관리 패키지·SSH 신뢰·kubeconfig·RBD 모듈·ACME 디렉터리 준비 |
| 5-3 | WSL → Bastion | 코드를 `/opt/interview`로 복사하고 목록에 지정한 구형 설치 파일만 정리 |
| 5-4 | Bastion | `bootstrap-user.sh`로 Python 환경·kubectl 준비, kubeconfig 연결, 클러스터 단계 검사 |

**완료 기준:** 클러스터 단계 검사 PASS. 실패하면 `.local/runtime-bootstrap.log` 또는 `.local/runtime-user.log`를 확인한다. 성공 후 6단계의 bootstrap을 직접 실행한다. 이름에 bootstrap이 들어가는 내부 준비 파일도 있지만, **이 명령은 플랫폼 앱을 설치하지 않는다.** `aws-management-prepare.sh`는 Bastion만 준비하는 보조 명령으로 이 전체 단계를 대체하지 않는다.

## 6. Argo CD와 서비스 자동 설치

**직접 실행 — WSL에서 아래 한 명령**

```bash
bash scripts/aws-lab.sh bootstrap
```

**자동 진행 — 명령이 끝날 때까지 아래 순서를 수행**

| 자동 단계 | 실행 주체 | 수행하는 일과 대기 조건 |
|---|---|---|
| 6-1 | Bastion의 bootstrap | EBS 볼륨 ID·실제 디스크 대조, 시간 동기화·노드 Ready·PG 저장소 확인 |
| 6-2 | bootstrap·ACME Job | namespace·계정 state 준비. TLS Secret이 없는 첫 설치는 공인 IP 인증서 발급 후 유효성 확인 |
| 6-3 | bootstrap | Secret 주입 → Argo CD 설치·Ready 대기 → AppProject·상위 lab 앱 등록 |
| 6-4 | 클러스터의 Argo CD | platform의 Rook·CSI·Ceph·저장소·Gateway·PG·Keycloak·계정·Prometheus·Dashboard 검사 진행 |
| 6-5 | Argo CD·bootstrap | platform 준비 후 resume의 PVC·샘플·웹 설치, 세 앱 완료 대기, 계정 파일 생성 |
| 6-6 | AWS 실행 명령 | `verify-lab.py --stage all --deep`을 자동 호출해 상태·로그인·권한·그래프 검사 |

최초 인증서 발급은 내부의 `aws/certificates.py --bootstrap`이 담당하며, TCP 80의 ACME 검증이 가능해야 한다. 이 내부 명령이나 `verify --deep`을 새 설치 순서에 별도 추가하지 않는다. 계정 파일은 Bastion에 생성되며 PC로 내려받거나 브라우저에서 로그인하는 것은 별도 작업이다.

**완료 기준:** 세 Application의 Synced·Healthy, Sync/Hook 성공, 마지막 전체 기능 검사 PASS. [wave와 준비 조건](architecture.md#gitops-설치-순서)을 참고한다. 새 PVC에는 공개 샘플 HTML만 넣고 기존 HTML·PDF는 보존한다.

**실패 시 확인:** 6-1~6-3은 bootstrap 오류, 6-4~6-5는 Argo CD의 실패 자원·Job, 6-6은 출력된 기능 검사 항목을 확인한다. 서비스 설치가 완료되고 검사만 실패했다면 원인 해결 후 `bash scripts/aws-lab.sh verify --deep`으로 검사만 다시 실행할 수 있다.

인증서 발급이 실패했다면 80 포트·ACME Job 로그·TLS Secret 상태를 먼저 확인한다. 빈 Secret만 남은 경우 bootstrap 반복만으로 재발급되지 않을 수 있다. 갱신 CronJob이 있으면 `bash scripts/aws-lab.sh certificates`로 발급을 다시 수행한 뒤 bootstrap을 재실행한다.

## 7. 접속과 결과 확인

**직접 실행 — PC의 WSL에서 외부 접근 검사**

```bash
bash scripts/aws-lab.sh status
.venv/bin/python scripts/aws-external-check.py
```

**자동 진행:** status는 노드·Pod 상태를 출력하고, 외부 검사 도구는 PC에서 TLS·관리 경로·관리 포트 공개 여부를 확인해 `.local/external-check.json`에 저장한다. **완료 기준:** 외부 검사 PASS. 실패하면 공인 주소·보안그룹·인증서·공개 라우트를 확인한다.

6단계에서 자동 실행된 deep 검사는 로그인 세션·로컬 port-forward와 임시 네트워크 검사 Job을 사용한다. 기존 서비스의 재설치·Pod 재시작은 수행하지 않는다.

**직접 진행 — 브라우저 로그인과 화면 확인**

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

**설치 후 자동 작업:** 인증서는 worker1의 hostNetwork Job과 `acme-renewer` CronJob이 갱신한다. 실행 주기는 UTC `17 */6 * * *`이며 한국 시간 03:17·09:17·15:17·21:17이다. PC를 끄더라도 클러스터에서 계속 실행된다. 최초 발급 이후 매번 PC에서 발급 명령을 입력하는 방식이 아니다. `/var/lib/interview-acme`는 ACME state이며 별도 보존한다.

종료 전 Terraform state·SSH 키·Bastion 계정 state·Keycloak DB 백업·실제 이력서·ACME state를 보호해 보관한다. `ExpiresOn` 태그는 자동 종료 예약이 아니다. EC2를 중지해도 EBS·EIP 비용은 남는다. 삭제는 `terraform plan -destroy`로 대상을 검토하는 별도 작업이며, 데이터 EBS의 `prevent_destroy`가 전체 삭제를 막을 수 있다. 이 설치 절차에는 데이터 삭제 명령을 포함하지 않는다.
