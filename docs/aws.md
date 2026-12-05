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

기존 Windows DPAPI 인증 파일은 그대로 보존합니다. 새 Bash 명령은 표준 AWS CLI profile/SSO 또는 현재 프로세스의 AWS 환경변수를 사용합니다. 인증 파일을 소스나 Git에 복사하지 않습니다.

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

`.local/aws/terraform-output.json`의 worker1 공인 IP를 `environments/aws/values.yaml`의 `baseURL`에 `https://공인IP`로 반영합니다. `edgeIP`는 worker1 사설 IP입니다. `runtime`은 이 주소가 실제 EIP와 같은지 검사하므로 먼저 수정합니다.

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
git add environments/aws/values.yaml
git commit -m "AWS 서비스 주소 설정"
git push origin main
./scripts/lab.sh aws bootstrap
```

자동 처리: EBS 식별·기존 PVC 검사 → 최초 공인 TLS 인증서·Secret 준비 → Argo CD 설치 → `lab` Application 생성 → **platform → resume** 배포 → 로그인·권한·Prometheus 검사. 실제 EIP와 `baseURL`이 다르면 중단합니다.

이후 인증서는 GitOps의 `acme-renewer` CronJob이 6시간마다 점검합니다. 발급용 HTTP 80과 서비스 HTTPS 443을 사용합니다. 최초 발급과 갱신 상태는 해당 Job/CronJob에서 확인합니다.

## 5. 접속과 게시

| 화면 | 접속 |
|---|---|
| 이력서 | `https://공인IP/` |
| Argo CD | `https://공인IP/argocd/` |
| Keycloak 관리 | 아래 터널 실행 후 `http://127.0.0.1:18081/auth/admin/master/console/` |
| Ceph Dashboard | 아래 터널 실행 후 `http://127.0.0.1:17000/ceph-dashboard/` |

```bash
./scripts/lab.sh aws keycloak-tunnel    # 별도 터미널에서 실행, Ctrl+C로 종료
./scripts/lab.sh aws ceph-tunnel        # 별도 터미널에서 실행, Ctrl+C로 종료
./scripts/lab.sh aws access            # .local/aws/access/web-access.json
./scripts/lab.sh aws check --deep
```

개인 이력서는 `.local/aws/resume-content/index.html`과 선택 파일 `resume.pdf`로 준비한 뒤 `./scripts/lab.sh aws publish`로 게시합니다. 일반 GitOps Sync는 기존 파일을 보존합니다.

## 기존 AWS를 main으로 전환

이 경우 새 설치의 `plan`·`apply`를 실행하지 않습니다.

```bash
./scripts/lab.sh aws adopt /기존/AWS/저장소
./scripts/lab.sh aws prepare
.venv/bin/python environments/aws/scripts/render.py
./scripts/lab.sh aws sync
./scripts/lab.sh aws bootstrap
```

`adopt`는 기존 SSH 키·known_hosts·Terraform state·입력값·개인 콘텐츠를 복사하고 동일성을 확인합니다. 기존 폴더는 백업으로 남으며, 이후 Terraform은 **새 main 체크아웃 한 곳에서만** 실행합니다. Bastion 비밀번호·CA·DB·PVC는 그대로 사용합니다.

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

설치 로그는 `.local/aws`에 있습니다. `cluster-install.log`는 Kubespray, `runtime-bootstrap.log`는 Bastion 준비 로그입니다. 앱 오류는 Bastion에서 `kubectl -n argocd get applications`와 실패한 Hook의 로그를 확인합니다. `recover-cni`는 API가 정상이고 Cilium이 없는 초기 설치 실패용입니다. `maintenance worker1|worker2`는 drain·재부팅을 수행하므로 일반 상태 확인에 사용하지 않습니다.

## 기존 실습 전체를 삭제하고 재설치

EC2와 Ceph 데이터를 모두 재생성하기로 결정한 경우에만 실행한다. Git 저장소·로컬 SSH 키·개인 원본 파일은 삭제하지 않는다. 현재 계정은 보존한 Terraform 입력의 `aws_account_id`와 같아야 한다.

```bash
bash environments/aws/scripts/rebuild.sh backup
bash environments/aws/scripts/rebuild.sh plan-destroy --approved-rebuild
# .local/aws/rebuild-destroy-plan.log 및 rebuild-destroy-review.json의 대상을 확인한다.
bash environments/aws/scripts/rebuild.sh apply-destroy --approved-rebuild
```

`backup`은 현재 AWS DB를 임시 DB에 복원해 계정·클라이언트·비밀번호 해시를 비교한 뒤 임시 DB를 지운다. DB dump, 이력서 HTML/PDF, Bastion의 비공개 web state, worker1의 ACME state를 `.local/aws/backups/시각/`에 내려받고 파일 해시를 검증한다. 이 폴더는 비밀번호·개인키를 포함하므로 Git에 넣지 않는다. AWS API 자격 증명은 백업에 포함하지 않는다.

삭제 계획은 현재 state의 자원과 정확히 일치하는지 검사한다. 데이터 EBS의 삭제 보호는 계획 작성 중에만 임시 override하고 원본 `prevent_destroy=true`는 유지한다. 적용은 검증된 백업과 state/계획 해시가 일치할 때만 가능하다. 기존 EC2를 정상 종료한 뒤 저장한 삭제 계획을 적용한다.

삭제 완료 후 이 문서의 1~4단계를 다시 실행한다. 기존 `known_hosts`는 백업하고 새 EC2의 호스트 키로 다시 수집해야 한다. 새 EIP를 values에 반영하고 push한 다음 bootstrap한다. 먼저 빈 Ceph의 샘플로 검증한 뒤 보존한 개인 콘텐츠를 `publish`한다. 옛 로그인 정보는 백업으로 남으며, DB/Secret을 복원하지 않은 신규 설치는 새 비밀번호를 생성한다. `access`로 새 정보를 내려받는다.
