# AWS 설치와 운영

서울 리전에 Ubuntu 24.04 ARM64 EC2 4대와 Ceph 전용 EBS를 만듭니다. **WSL/Linux 저장소 루트의 Bash**에서 실행합니다. AWS CLI 인증은 이 PC에만 설정하며 EC2로 AWS 자격 증명을 전달하지 않습니다.

## 1. 인증과 사전 점검

AWS CLI v2, `git`, `curl`, `unzip`, `python3-venv`, `rsync`가 필요합니다. 조직에서 사용하는 AWS CLI profile 또는 SSO로 인증합니다.

```bash
export AWS_PROFILE=사용할-profile
export AWS_REGION=ap-northeast-2
aws sts get-caller-identity
./scripts/lab.sh aws preflight
./scripts/lab.sh aws prepare
./scripts/lab.sh aws images
```

인증 파일과 AWS 비밀키는 소스나 Git에 넣지 않습니다.

자동 처리:

1. `preflight`: 계정·vCPU 한도·ARM64 Ubuntu AMI·가격 자료 조회.
2. `prepare`: 고정 버전 도구·Python·SSH 키와 Terraform backend 준비.
3. `images`: 배포할 이미지의 ARM64 지원 확인.

생성물은 `.local/aws`에 저장됩니다. Terraform 코드는 `environments/aws/terraform`, 상태 파일은 `.local/aws/terraform.tfstate`입니다.

## 2. 새 인프라 계획과 생성

```bash
./scripts/lab.sh aws plan
# .local/aws/terraform-plan.log에서 생성 자원을 확인한다.
./scripts/lab.sh aws apply
```

`plan`은 현재 관리자 공인 IP를 `/32`로 제한하고 계정·AMI·SSH 공개키·만료일 태그를 저장합니다. **새 환경 생성 전용**으로, 기존 state에 자원이 있으면 중단합니다. 계획은 EC2 4대·전용 EBS 20 GiB·EIP 2개인지 검사합니다.

`apply`부터 AWS 비용이 발생합니다. 검토한 저장 계획만 적용하며 EC2 상태 검사 완료까지 기다립니다. 만료일 태그는 자동 삭제 예약이 아닙니다.

## 3. 주소 확정과 Kubernetes·Bastion 준비

`.local/aws/terraform-output.json`의 worker1 공인 IP를 `environments/aws/values.yaml`의 `baseURL`에 `https://공인IP`로 반영하고 README의 접속 주소도 바꿉니다. `edgeIP`는 worker1 사설 IP입니다. `runtime`은 이 주소가 실제 EIP와 같은지 검사하므로 먼저 수정합니다.

```bash
./scripts/lab.sh aws cluster
./scripts/lab.sh aws runtime
```

`cluster` 자동 처리: Terraform 출력 → `.local/aws/inventory/hosts.yaml`·SSH config 생성 → Bastion 경유 SSH 점검 → Kubespray 설치. 공통 inventory 위에 AWS의 Envoy 권한 차이만 덮어씁니다.

`runtime` 자동 처리: 공통 bootstrap 조립 → 노드 RBD 모듈·Bastion SSH 신뢰·kubeconfig 준비 → 소스 전송 → Kubernetes 상태 검사. 이 단계까지 앱은 설치하지 않습니다.

완료 기준: `cp1`, `worker1`, `worker2`가 `Ready`이고 Cilium이 정상입니다.

## 4. 자동 앱 배포

3단계에서 수정한 AWS 주소를 Git에 게시한 다음 bootstrap합니다. Argo CD는 main의 values를 읽습니다.

```bash
git add environments/aws/values.yaml README.md
git commit -m "AWS 서비스 주소 설정"
git push origin main
./scripts/lab.sh aws bootstrap
```

자동 처리: EBS 식별·기존 PVC 검사 → 최초 공인 TLS 인증서·Secret 준비 → Argo CD 설치 → `lab` Application 생성 → **platform → resume** 배포 → 로그인·권한·Prometheus 검사. 실제 EIP와 `baseURL`이 다르면 중단합니다.

새 설치는 계정을 생성하고 빈 콘텐츠 볼륨에 샘플 이력서를 넣습니다. 재실행은 기존 계정과 콘텐츠를 보존합니다.

이후 인증서는 GitOps의 `acme-renewer` CronJob이 6시간마다 점검합니다. 발급용 HTTP 80과 서비스 HTTPS 443을 사용합니다. 최초 발급과 갱신 상태는 해당 Job/CronJob에서 확인합니다.

## 5. 접속과 게시

현재 공개 주소는 [README 접속 안내](../README.md#접속)에 있습니다.

| 화면 | 접속 | 계정 |
|---|---|---|
| 이력서 | `https://공인IP/` | `viewer` |
| Argo CD | `https://공인IP/argocd/` → Keycloak 로그인 | `operator` |
| Keycloak 관리 | 아래 터널 실행 후 `http://127.0.0.1:18081/auth/admin/master/console/` | `lab-admin` |
| Ceph Dashboard | 아래 터널 실행 후 `http://127.0.0.1:17000/ceph-dashboard/` | `admin` |

EC2를 기동한 상태에서 접속합니다. Argo CD의 로컬 `admin`은 SSO 장애 시 사용합니다. 비밀번호는 비공개 문서로 별도 전달하며, 관리 화면은 SSH 키와 허용된 관리자 IP가 필요합니다.

```bash
./scripts/lab.sh aws keycloak-tunnel    # 별도 터미널에서 실행, Ctrl+C로 종료
./scripts/lab.sh aws ceph-tunnel        # 별도 터미널에서 실행, Ctrl+C로 종료
./scripts/lab.sh aws access            # .local/aws/access/web-access.json
./scripts/lab.sh aws check --deep
```

`access`는 비밀번호를 터미널에 출력하지 않고 위 로컬 파일로 받습니다. 개인 이력서는 다음과 같이 게시합니다.

```bash
mkdir -p .local/aws/resume-content
# 이 폴더에 index.html, 필요하면 resume.pdf를 복사한다.
./scripts/lab.sh aws publish
```

HTML은 필수이고 PDF는 선택입니다. `publish`가 기존 파일을 백업하고 교체하며, 일반 GitOps Sync는 파일을 보존합니다. 게시 후 `check --deep`으로 로그인·권한·그래프를 확인합니다.

## 변경과 오류 확인

```bash
./scripts/lab.sh aws status
./scripts/lab.sh aws ssh
./scripts/lab.sh aws external-check    # 외부 HTTPS와 관리 포트 차단 검사
./scripts/lab.sh aws audit             # AWS 인증 필요, 실제 자원과 state 비교
```

기존 인프라 변경 계획은 보존한 입력과 state로 작성합니다.

```bash
.tools/bin/terraform -chdir=environments/aws/terraform plan \
  -var-file=../../../.local/aws/deployment.auto.tfvars.json
```

설치 로그는 `.local/aws`에 있습니다. `cluster-install.log`는 Kubespray, `runtime-bootstrap.log`는 Bastion 준비 로그입니다. 앱 오류는 Bastion에서 `kubectl -n argocd get applications`와 실패한 Job의 로그를 확인합니다. 소스 변경 반영은 [실행 흐름](code-reading.md#6-점검과-수정-범위를-구분한다)을 따릅니다.

## 기존 실습 전체를 삭제하고 재설치

EC2와 Ceph 데이터가 삭제됩니다. 현재 AWS 계정이 보존한 Terraform 입력의 `aws_account_id`와 같은지 확인합니다. Git 저장소·로컬 SSH 키·개인 원본 파일은 유지합니다.

```bash
bash environments/aws/scripts/rebuild.sh backup
bash environments/aws/scripts/rebuild.sh plan-destroy --approved-rebuild
# .local/aws/rebuild-destroy-plan.log 및 rebuild-destroy-review.json의 대상을 확인한다.
bash environments/aws/scripts/rebuild.sh apply-destroy --approved-rebuild
```

`backup`은 DB를 임시 복원해 확인하고, DB·HTML/PDF·인증 상태를 `.local/aws/backups/시각/`에 저장합니다. 비밀번호·개인키가 포함되므로 이 폴더는 Git에 넣지 않습니다. 삭제는 검증된 백업과 저장한 계획이 일치할 때만 적용합니다.

삭제 후 1~5단계를 다시 실행합니다. 기존 `known_hosts`를 백업하고 새 호스트 키로 수집해야 합니다. 새 EIP를 values와 README에 반영하고 main에 push한 뒤 bootstrap합니다. 실제 이력서는 `publish`로 게시합니다. 이전 DB·계정은 자동 복원하지 않으므로 `access`로 새 접속 정보를 받습니다.
