# 파일 설명과 코드 읽는 순서

설치할 때는 [Vagrant 절차](vagrant.md) 또는 [AWS 절차](aws.md)를 따른다. 이 문서는 **각 파일의 역할과 실행 영향**을 찾는 사전이다. 실행 파일 맨 위에도 같은 내용을 주석으로 적었다. 내부 모듈·Job 코드를 순서대로 직접 실행하는 설치 목록은 아니다.

## 먼저 이해할 다섯 지점

1. `lab.json` 또는 Terraform: 서버의 주소·CPU·메모리·디스크를 정한다.
2. inventory와 `k8s_cluster.yml`: Ansible이 어느 서버에 어떤 Kubernetes를 설치할지 정한다.
3. `platform/install.py`의 `main()`: Secret·TLS·Argo CD와 부모 앱을 준비한다.
4. `applications.yaml`과 `health.yaml`: platform이 준비된 뒤 resume을 설치하도록 연결한다.
5. 이력서 `resources.yaml`: HTTPRoute → 로그인 프록시 → Nginx → 읽기 전용 PVC 순서로 읽는다.

`service-resume`은 Nginx Pod의 Kubernetes ServiceAccount다. `viewer` 같은 웹 로그인 계정과 구분한다. PG는 Keycloak의 계정을 저장하고 이력서 파일은 Ceph에 둔다.

## 자주 나오는 표현

| 표현 | 읽는 방법 |
|---|---|
| `param`, `argparse`, `case` | 받을 명령·선택지를 선언하거나 분기한다. |
| `ROOT`, `PAYLOAD`, `STATE` | 소스 루트, Bastion 실행 코드, 비공개 계정·백업 위치다. |
| `set -euo pipefail` | 셸의 실패·미정의 변수·파이프 실패를 숨기지 않고 중단한다. |
| `import`, `def`, `main()` | 함수 가져오기, 함수 정의, 실제 실행 흐름이다. |
| `p.kubectl(...)`, `p.apply(...)` | 공통 모듈로 Kubernetes 명령을 실행하거나 자원을 적용한다. |
| `assert`, `raise`, `test` | 예상과 다르면 멈춘다. 실패 이유를 먼저 확인한다. |
| `apiVersion`, `kind`, `metadata` | 리소스 API·종류·이름·namespace다. |
| `spec` / `status` | Git이 원하는 상태 / 클러스터가 보고하는 현재 상태다. |
| `labels`, `selector` | 대상에 붙인 표식과 그 표식으로 대상을 찾는 조건이다. |
| `requests`, `limits` | 배치에 필요한 자원과 사용 상한이다. CPU 100m은 0.1코어다. |
| `readinessProbe`, `livenessProbe` | 요청 받을 준비 여부와 재시작 필요 여부를 확인한다. |
| `secretKeyRef`, `volumeMounts` | Secret 값 참조와 컨테이너에 연결할 파일·볼륨이다. |
| `{{ .Values.x }}` | Helm이 환경값으로 채우는 자리다. |
| `sync-wave`, `hook: Sync` | 적용 순서와 성공을 기다리는 설치 Job이다. |

아래 링크의 **V / A는 각각 Vagrant / AWS 브랜치**다. 같은 경로라도 구현이 다를 수 있으므로 현재 환경의 링크를 읽는다. 명령은 해당 브랜치 체크아웃에서 실행한다. 파일 목록은 Git 추적 소스 기준이며 비공개 생성 파일과 미추적 실험 파일은 포함하지 않는다.

## Vagrant 실행 파일

| 파일 | 역할·호출 위치 | 입력과 영향 |
|---|---|---|
| [vagrant/lab.ps1](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/lab.ps1) | Windows 실행 창구. Windows PowerShell의 lab 함수 | lab.json·소스 → VM 생성/설치/게시/조회/종료; 명령에 따라 영향이 다름 |
| [vagrant/Vagrantfile](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/Vagrantfile) | VM·네트워크·전용 디스크 정의. lab up이 호출하는 Windows Vagrant | lab.json → VirtualBox VM 4대와 provisioning |
| [vagrant/scripts/common.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/scripts/common.sh) | VM 기본 패키지와 접속 준비. Vagrant가 각 VM에서 root로 호출 | 복사된 SSH 공개키 → 패키지·authorized_keys 변경 |
| [vagrant/scripts/bastion.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/scripts/bastion.sh) | Bastion 설치 도구 준비. Vagrant가 Bastion에서 root로 호출 | 전용 SSH 키·소스 → 키 설치·패키지 설치·setup-kubespray 호출 |
| [vagrant/scripts/refresh-payload.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/scripts/refresh-payload.sh) | 관리하는 실행 코드 복사와 구형 코드 정리. Vagrant의 refresh-payload provisioner | 소스 파일 목록 → /opt/interview 갱신; 비공개 데이터 보존 |
| [vagrant/payload/setup-kubespray.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/setup-kubespray.sh) | 고정 버전 Kubespray와 Python 준비. bastion.sh가 Bastion의 vagrant 사용자로 호출 | lab.json의 tag·commit → 저장소·venv·inventory 생성; 클러스터 설치 전 단계 |
| [vagrant/payload/render-inventory.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/render-inventory.py) | VM 사양을 Ansible inventory로 변환. setup-kubespray.sh 및 cluster.sh가 Bastion에서 호출 | lab.json → inventory/hosts.json; Bastion은 K8s 노드에서 제외 |
| [vagrant/payload/cluster.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/cluster.sh) | Kubernetes 설치 후 서비스 bootstrap 연결. lab cluster → Bastion /opt/interview | inventory·group_vars → Kubespray 적용·kubeconfig 설치·platform/install.py 호출 |
| [vagrant/payload/time-sync.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/time-sync.sh) | 로그인·TLS 오류 예방을 위한 시간 동기화. platform/install.py가 Bastion과 각 노드에서 sudo로 호출 | NTP 서버 설정 → 시간 서비스 재시작·동기화 확인 |
| [vagrant/payload/check.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/check.sh) | 클러스터와 서비스 상태 조회. lab check → Bastion | kubeconfig → 노드·PVC·Gateway·Application 출력; 로그인 검사는 하지 않음 |
| [vagrant/payload/platform/install.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/platform/install.py) | Secret·TLS·Argo CD·상위 앱 bootstrap. lab cluster 마지막 또는 lab bootstrap → Bastion | lab.json·config.yaml·기존 state → 디스크 검사·인증 준비·GitOps 시작 |
| [vagrant/payload/resume/check-ceph-disk.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/resume/check-ceph-disk.py) | Ceph 대상 디스크 검증. platform/install.py가 worker1에서 sudo Python으로 호출 | 요청 용량·연결 디스크 → 안전한 디스크 경로 또는 실패; 포맷하지 않음 |
| [vagrant/payload/resume/common.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/resume/common.py) | 게시 도구의 공통 함수. resume/publish.py가 import | platform 모듈 → kubectl·대기 함수 제공; 독립 실행 명령이 아님 |
| [vagrant/payload/resume/publish.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/resume/publish.py) | 개인 이력서 명시적 교체. lab publish → Bastion | resume/content → 기존 파일 백업·쓰기 Pod/Job·PVC 교체·해시 확인 |
| [gitops/platform/files/identity.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/files/identity.py) | 로그인 realm·클라이언트·사용자 설정. Argo CD platform의 Sync Job | 마운트한 credentials·환경값 → Keycloak API 변경; 기존 비밀번호 재사용 |

## AWS PC 실행 파일

| 파일 | 역할·호출 위치 | 입력과 영향 |
|---|---|---|
| [scripts/setup-wsl.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/setup-wsl.sh) | 고정 버전 로컬 도구 설치. aws-prepare.sh → WSL x86_64 | versions.json·requirements → .tools·.venv 생성; 다운로드 해시 확인 |
| [scripts/aws-session.ps1](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-session.ps1) | Windows DPAPI 인증정보를 WSL에 전달. Windows PowerShell; ImportClipboard 또는 WslArguments | 로컬 암호화 자격증명 → 자식 프로세스 환경변수; EC2 자원 생성 없음 |
| [scripts/aws-preflight.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-preflight.sh) | AWS 설치 조건과 비용 입력 조회. AWS 인증된 WSL, 새 설치 2단계 | AWS API → .local/aws-preflight; 인프라 생성 없음, IPv4 단가는 코드 가정 |
| [scripts/aws-prepare.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-prepare.sh) | 도구·키·Terraform 초기화. WSL, preflight 다음 | versions·infra → .venv·.tools·SSH 키·Terraform init/fmt/validate |
| [scripts/aws-images.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-images.py) | ARM64 이미지 사전 검사. WSL .venv/bin/python, prepare 다음 | GitOps·공식 차트·레지스트리 → .local/image-preflight/images.json; EC2 생성 없음 |
| [scripts/aws-plan.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-plan.sh) | 새 환경 생성 계획 작성. AWS 인증된 WSL, 새 설치 3단계 | preflight·관리자 IP·공개키 → tfvars와 .local/aws.tfplan; 기존 환경 변경용 아님 |
| [scripts/aws-apply.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-apply.sh) | 검토한 AWS 생성 계획 적용. AWS 인증된 WSL, 계획 검토 후 | aws.tfplan·이미지 검사 결과 → 유료 EC2/EBS/네트워크 생성·Terraform 출력 |
| [scripts/aws-render.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-render.py) | AWS 접속·inventory·실행값 생성. aws-cluster.sh → WSL | Terraform 출력 → inventory/aws/hosts.yaml·ssh_config·aws-lab.json; 로컬 파일 갱신 |
| [scripts/aws-cluster.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-cluster.sh) | EC2에 Kubernetes·Cilium 설치. AWS 체크아웃의 WSL | 생성한 inventory → Bastion 경유 Kubespray cluster.yml 적용 |
| [scripts/aws-stage.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-stage.py) | AWS 실행 소스 조립. runtime·sync-runtime·code-check가 WSL에서 호출 | Terraform 기반 lab·GitOps 값 → .local/payload; 주소 일치 검사·기존 개인 content 보존 |
| [scripts/aws-runtime.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-runtime.sh) | Bastion·노드의 실행 환경 준비. WSL, Kubespray 설치 다음 | payload·bootstrap inventory → Ansible 준비·rsync·구형 코드 정리·클러스터 검사 |
| [scripts/aws-management-prepare.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-management-prepare.sh) | Bastion만 부분 준비. WSL의 보조 명령; inventory 생성 후 | payload·bootstrap.yml → Bastion 도구·소스; 전체 aws-runtime 대체용 아님 |
| [scripts/aws-sync-runtime.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-sync-runtime.sh) | 기존 Bastion 실행 코드 갱신. AWS 체크아웃의 WSL | .local/payload → rsync·구형 코드 정리; bootstrap과 Git push는 별도 |
| [scripts/aws-lab.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-lab.sh) | 설치·검사·접속 명령 분기. AWS 체크아웃의 WSL | ssh_config·명령 인수 → 원격 bootstrap/게시/검사 또는 로컬 SSH 터널 |
| [scripts/aws-code-check.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-code-check.sh) | 소스·렌더링·테스트 검사. 도구·inventory·Terraform 출력이 준비된 WSL | 소스 → payload 갱신·Python 테스트·Terraform mock test·Git 제외 검사; 시스템 Python에도 yaml 필요 |
| [scripts/aws-external-check.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-external-check.py) | PC에서 TLS·관리 포트 공개 여부 검사. WSL .venv/bin/python, 서비스 설치 후 | Terraform 출력 → HTTP·TCP 조회와 .local/external-check.json; 서비스 변경 없음 |
| [scripts/aws-audit.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-audit.sh) | 실제 AWS 자원과 Terraform 차이 점검. AWS 인증된 WSL | state·AWS API → 계획·보안그룹·볼륨·CPU credit 보고서; 차이가 있으면 실패 |
| [scripts/aws-console.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-console.sh) | worker2 EC2 상태·콘솔 로그 조회. AWS 인증된 WSL | Terraform 출력·AWS API → .local/worker2-console.log; 재부팅 없음 |
| [scripts/aws-export-access.ps1](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-export-access.ps1) | 계정 파일을 Windows로 가져오기. 현재 PC의 Windows 로컬 복사본 전용 보조 도구 | 고정 WSL 경로·현재 공인 IP → ACL 제한 파일; UNC 실행과 새 IP에는 경로 수정 필요 |
| [scripts/aws-maintenance.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-maintenance.sh) | 지정 워커의 계획 재부팅. AWS 인증된 WSL, worker1 또는 worker2 인수 | instance ID → drain·RBD 해제·재부팅·uncordon·검사; 서비스 중단 가능 |
| [scripts/aws-recover-cni.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-recover-cni.sh) | 초기 Cilium 설치 중단 복구. WSL의 예외 복구 명령 | inventory → recover-cni.yml; API 정상·Cilium 미설치 조건에서만 적용 |
| [scripts/aws-snapshot.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-snapshot.sh) | 검토할 공개 코드 index 구성. WSL의 Git 작업 보조 명령 | 작업 트리 → git add 및 GitHub API용 내보내기; DB/VM 백업 명령 아님 |
| [scripts/aws-publish-code.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-publish-code.sh) | 코드 commit·push. WSL의 Git 게시 보조 명령 | 검토한 변경 → snapshot·commit·origin push; 설치 절차에는 불필요 |
| [scripts/aws-git-export.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-git-export.py) | Git index를 API 전송 형식으로 내보내기. aws-snapshot.sh → WSL | 검토한 index → .local/github-export.json; 민감 파일·키 패턴 차단 |
| [scripts/aws-align-git.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/scripts/aws-align-git.py) | 원격 commit과 동일한 로컬 index 연결. WSL, 게시 commit SHA 인수 | 원격 fetch·tree 일치 검사 → git reset --soft; 일반 설치에 사용하지 않음 |

## AWS Bastion·검사·Job 파일

| 파일 | 역할·호출 위치 | 입력과 영향 |
|---|---|---|
| [aws/bootstrap.yml](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/bootstrap.yml) | Bastion·노드 관리 환경 설정. aws-runtime.sh의 Ansible, WSL에서 실행 | bootstrap inventory·키 → 패키지·SSH 신뢰·kubeconfig·RBD 모듈 준비 |
| [aws/bootstrap-user.sh](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/bootstrap-user.sh) | Bastion 사용자 도구 준비. aws-runtime.sh → Bastion ubuntu 사용자 | /opt/interview → Python·kubectl 설치; prepare 인수 없으면 kubeconfig 수정·클러스터 검사 |
| [aws/lvm-guard.yml](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/lvm-guard.yml) | 네트워크 RBD 장치를 호스트 LVM 검색에서 제외. bootstrap.yml이 import하는 Ansible | worker1·worker2 → LVM 패키지와 /etc/lvm/lvmlocal.conf 변경 |
| [aws/recover-cni.yml](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/recover-cni.yml) | 중단된 초기 네트워크 설치 복구. aws-recover-cni.sh의 Ansible | API·Cilium 부재 검사 → Kubespray 네트워크 역할 재적용; 정상 클러스터용 아님 |
| [aws/cleanup-runtime.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/cleanup-runtime.py) | 폐기된 설치 파일 복사본 제거. stage 및 runtime/sync-runtime 내부 호출 | 고정 파일 목록 → payload 안의 해당 파일만 삭제; state·content 제외 |
| [aws/certificates.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/certificates.py) | 일회성 ACME 인증서 Job 실행. bootstrap 또는 aws-lab certificates → Bastion | Git 관리 CronJob → Job·TLS Secret 갱신; 첫 설치에만 --bootstrap 허용 |
| [aws/ceph-security.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/ceph-security.py) | 초기 Ceph AES256K 전환 보조. Bastion의 예외 작업; 일반 설치 순서에 없음 | 커널·CSI·기존 PVC·키 검사 → CephCluster 인증 설정 변경; 기존 데이터 환경에서 임의 실행 금지 |
| [aws/check-admin-console.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/check-admin-console.py) | Keycloak 관리 화면 로그인 검사. Bastion의 기본 모드 | 로컬 터널·관리자 state → PKCE 로그인 검사; --configure는 제거된 함수를 참조하므로 사용하지 않음 |
| [aws/verify-gitops.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/verify-gitops.py) | 세 Application과 Hook 성공 확인. Bastion /opt/interview/.venv/bin/python | Kubernetes 상태 → Synced·Healthy·Succeeded 검사; 설치 없음 |
| [aws/verify-migration.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/verify-migration.py) | GitOps 전환 전후 데이터 동일성 비교. Bastion, before 또는 after 인수 | PVC·파일·DB·Secret → 비공개 기준값·DB 백업 또는 비교; 신규 설치에는 불필요 |
| [aws/verify-network.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/verify-network.py) | DNS와 노드 간 Pod 통신 검사. Bastion의 선택 검사 | 임시 Pod/Job 생성 → DNS·통신 검사 → 정리; 조회 전용 아님 |
| [aws/verify-persistence.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/verify-persistence.py) | 재시작과 DB 복원 시 데이터 유지 검사. Bastion의 중단 가능한 점검 시간 | DB 백업·임시 DB 복원·앱 Pod 재생성 → PVC·계정·파일·지표 비교; 서비스 중단 가능 |
| [aws/verify-seed.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/verify-seed.py) | 빈 볼륨 초기화와 재실행 보존 검사. Bastion의 선택 검사 | Git seed 코드·임시 emptyDir Job → 샘플과 기존 파일 보존 확인 → Job 정리 |
| [aws/tests/test_verification.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/tests/test_verification.py) | 검사 코드의 거짓 성공·변경 방지 테스트. WSL unittest 또는 aws-code-check.sh | mock 상태 → verify-lab 동작 검사; 실제 클러스터 접근 없음 |
| [vagrant/payload/platform/install.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/platform/install.py) | AWS Secret·공인 TLS·Argo CD·상위 앱 bootstrap. aws-lab bootstrap → Bastion | AWS lab·config·기존 state → EBS 검사·최초 ACME·인증 준비·GitOps 시작 |
| [vagrant/payload/platform/verify.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/platform/verify.py) | 플랫폼 로그인·OIDC·권한 검사. verify-lab --deep → Bastion | 계정 state·HTTPS → 로그인·관리 API·Argo CD 권한 확인; 설치 없음 |
| [vagrant/payload/resume/check-ceph-disk.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/resume/check-ceph-disk.py) | Ceph EBS 볼륨 식별·안전 검사. platform/install.py가 worker1에서 sudo Python으로 호출 | 용량·EBS ID·NVMe serial → 전용 디스크 경로 또는 실패; 포맷하지 않음 |
| [vagrant/payload/resume/common.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/resume/common.py) | 원격 명령·Kubernetes 대기 함수. AWS 검사·게시 도구가 import | platform 모듈·lab → 공통 함수 제공; 독립 실행 명령이 아님 |
| [vagrant/payload/resume/publish.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/resume/publish.py) | 개인 HTML·PDF 명시적 교체. aws-lab resume-publish → Bastion | resume/content → 기존 파일 백업·쓰기 Job·PVC 교체·기능 검사 |
| [vagrant/payload/resume/pdf_content.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/resume/pdf_content.py) | 개인 PDF 전송 모듈. resume/publish.py가 import | content/selection.json·PDF → 임시 쓰기 Job·백업·해시 확인; PDF는 Git/ConfigMap에 넣지 않음 |
| [vagrant/payload/resume/verify.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/resume/verify.py) | 이력서 로그인·파일·권한 검사. verify-lab --deep 또는 publish → Bastion | 공개 URL·개인 state → 인증·해시·권한 확인; 네트워크 차단 검사 Job 생성 후 정리 |
| [vagrant/payload/resume/monitoring.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/resume/monitoring.py) | Ceph Dashboard의 실제 그래프 데이터 검사. aws-lab monitoring 또는 verify-lab --deep → Bastion | Dashboard API → 수집 대상 3개와 그래프 확인; 설치·설정 변경 없음 |
| [vagrant/payload/verify-lab.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/verify-lab.py) | 단계별 상태·기능 검사 진입점. aws-lab verify 또는 bootstrap → Bastion | --stage·--deep·--wait → 상태·기능 검사; deep은 임시 Job 생성, 서비스 재설치·재시작 없음 |
| [gitops/platform/files/identity.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/files/identity.py) | 로그인 realm·클라이언트·사용자 설정. Argo CD platform의 Sync Job | credentials·환경값 → Keycloak API 변경; AWS 관리 realm은 터널 주소 사용 |
| [gitops/platform/files/acme-renew.py](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/files/acme-renew.py) | IP 인증서 발급·갱신. ACME Job/CronJob의 worker1 컨테이너 | PUBLIC_IP·ACME state → 인증서와 지정 TLS Secret 변경; 80 포트 사용 |

## 설정·선언 파일

설정 파일은 설치 도구나 Argo CD가 읽는다. JSON에는 주석을 넣을 수 없어 항목의 의미를 이 표에서 설명한다.

| 파일 | 소스 | 필요한 이유 |
|---|---|---|
| `.gitattributes` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/.gitattributes) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/.gitattributes) | Windows/Linux 텍스트 줄바꿈 규칙 |
| `.gitignore` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/.gitignore) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/.gitignore) | state·키·개인 이력서·도구·캐시의 Git 제외 규칙 |
| `apps/resume/index.html` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/apps/resume/index.html) | 이전 공개 샘플 복사본; 현재 GitOps 설치는 gitops/aws/resume/index.html 사용 |
| `aws/gitops-release.txt` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/gitops-release.txt) | GitOps 전환 소스 식별 표식; 설치 진입점 아님 |
| `aws/lab-template.json` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/aws/lab-template.json) | AWS runtime lab 생성용 틀; Terraform 출력으로 실제 주소·볼륨 ID 주입 |
| `gitops/aws/bootstrap-values.yaml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/aws/bootstrap-values.yaml) | AWS 부모 앱의 브랜치·주소·환경 경로 |
| `gitops/aws/platform-values.yaml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/aws/platform-values.yaml) | AWS 플랫폼 주소·ARM64 이미지·인증서·보안 설정 |
| `gitops/aws/resume/index.html` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/aws/resume/index.html) | 공개 샘플 이력서; 개인 이력서 원본이 아님 |
| `gitops/aws/resume/kustomization.yaml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/aws/resume/kustomization.yaml) | 이력서 YAML과 공개 샘플 ConfigMap을 묶는 Kustomize 진입점 |
| `gitops/aws/resume/resources.yaml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/aws/resume/resources.yaml) | 웹·인증 프록시·ServiceAccount·PVC·HTTPRoute·NetworkPolicy |
| `gitops/aws/resume/seed.yaml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/aws/resume/seed.yaml) | 빈 PVC에만 샘플을 넣는 Sync Job; 기존 HTML·PDF 보존 |
| `gitops/bootstrap/Chart.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/bootstrap/Chart.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/bootstrap/Chart.yaml) | 상위 Application을 생성하는 Helm 차트 이름·버전 |
| `gitops/bootstrap/templates/applications.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/bootstrap/templates/applications.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/bootstrap/templates/applications.yaml) | platform·resume Application과 source·sync wave·자동 동기화 정의 |
| `gitops/bootstrap/values.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/bootstrap/values.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/bootstrap/values.yaml) | 상위 앱의 기본 저장소·브랜치·주소·디스크 값 |
| `gitops/platform/Chart.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/Chart.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/Chart.yaml) | 플랫폼 Helm 차트 이름·버전 |
| `gitops/platform/csi-values.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/csi-values.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/csi-values.yaml) | 공식 Ceph CSI 차트의 드라이버·자원량 설정 |
| `gitops/platform/files/prometheus.yml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/files/prometheus.yml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/files/prometheus.yml) | Ceph mgr·exporter·Prometheus 자신의 수집 대상 |
| `gitops/platform/rook-values.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/rook-values.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/rook-values.yaml) | 공식 Rook 차트의 배치·자원량·CRD 설치 설정 |
| `gitops/platform/templates/acme.yaml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/templates/acme.yaml) | AWS ACME ServiceAccount·제한된 Secret 권한·CronJob·스크립트 ConfigMap |
| `gitops/platform/templates/ceph.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/templates/ceph.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/templates/ceph.yaml) | CephCluster·풀·StorageClass·Dashboard 연결; AWS는 Prometheus endpoint를 Rook에 선언 |
| `gitops/platform/templates/configure.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/templates/configure.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/templates/configure.yaml) | 계정 설정·Dashboard 검사 Sync Job과 스크립트 ConfigMap |
| `gitops/platform/templates/monitoring.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/templates/monitoring.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/templates/monitoring.yaml) | Prometheus Deployment·PVC·설정·Ceph FSID 참조 |
| `gitops/platform/templates/services.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/templates/services.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/templates/services.yaml) | PostgreSQL·Keycloak·Gateway·Service·HTTPRoute·NetworkPolicy |
| `gitops/platform/values.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/platform/values.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/gitops/platform/values.yaml) | 플랫폼 기본 주소·이미지·서비스 설정 |
| `gitops/vagrant/resume/index.html` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/vagrant/resume/index.html) | 공개 샘플 이력서; 개인 이력서 원본이 아님 |
| `gitops/vagrant/resume/kustomization.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/vagrant/resume/kustomization.yaml) | 이력서 YAML과 공개 샘플 ConfigMap을 묶는 Kustomize 진입점 |
| `gitops/vagrant/resume/resources.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/vagrant/resume/resources.yaml) | 웹·인증 프록시·ServiceAccount·PVC·HTTPRoute·NetworkPolicy |
| `gitops/vagrant/resume/seed.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/gitops/vagrant/resume/seed.yaml) | 빈 PVC에만 샘플을 넣는 Sync Job; 기존 HTML·PDF 보존 |
| `infra/.terraform.lock.hcl` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/infra/.terraform.lock.hcl) | AWS provider 버전과 패키지 체크섬을 고정하는 lock 파일 |
| `infra/main.tf` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/infra/main.tf) | VPC·보안그룹·EC2·EIP·암호화 EBS; 데이터 볼륨 삭제 보호 |
| `infra/outputs.tf` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/infra/outputs.tf) | 노드 주소·instance ID·볼륨 ID를 후속 도구에 전달 |
| `infra/terraform.tfvars.example` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/infra/terraform.tfvars.example) | 공개 예시 입력; 실제 값은 Git 제외된 deployment.auto.tfvars.json 사용 |
| `infra/tests/architecture.tftest.hcl` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/infra/tests/architecture.tftest.hcl) | mock provider로 노드 수·보안·삭제 보호 검사; 실제 AWS 자원 생성 없음 |
| `infra/variables.tf` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/infra/variables.tf) | 계정·리전·관리자 CIDR·AMI·SSH 키 등 입력과 검증 |
| `infra/versions.tf` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/infra/versions.tf) | Terraform·AWS provider 버전 제약 |
| `inventory/aws/group_vars/k8s_cluster.yml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/inventory/aws/group_vars/k8s_cluster.yml) | AWS Kubespray 값; aws-render.py가 공통값과 443 포트 권한으로 재생성 |
| `inventory/aws/group_vars/kube_control_plane.yml` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/inventory/aws/group_vars/kube_control_plane.yml) | 제어 노드 설치 관련 AWS 추가 설정 |
| `kubespray/group_vars/k8s_cluster.yml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/kubespray/group_vars/k8s_cluster.yml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/kubespray/group_vars/k8s_cluster.yml) | Kubernetes·Cilium·Gateway API 옵션; Argo CD addon은 끄고 bootstrap으로 설치 |
| `requirements.txt` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/requirements.txt) | AWS Python 도구의 패키지 버전 |
| `vagrant/lab.json` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/lab.json) | Vagrant VM 주소·CPU·메모리·디스크·Kubespray 버전 |
| `vagrant/payload/platform/config.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/platform/config.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/platform/config.yaml) | bootstrap 버전·저장소·주소·TLS 입력; AWS stage에서 환경값 보완 |
| `vagrant/payload/platform/health.yaml` | [V](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/vagrant-lab/vagrant/payload/platform/health.yaml) · [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/vagrant/payload/platform/health.yaml) | Application·Ceph 상태 판정 Lua; 부모 wave의 대기 조건 |
| `versions.json` | [A](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/versions.json) | AWS PC 도구와 서비스의 기준 버전 목록; 실제 사용 위치도 함께 확인 |

## 생성 파일의 위치

| 위치 | 만드는 도구와 의미 |
|---|---|
| Vagrant Bastion `/opt/interview/inventory/hosts.json` | render-inventory.py가 생성하는 접속 목록 |
| AWS `inventory/aws/hosts.yaml` | aws-render.py가 생성하는 접속 목록, Git 제외 |
| AWS `.local/ssh_config`, `.local/aws-lab.json` | Terraform 출력으로 만든 접속·실행값 |
| AWS `infra/terraform.tfstate` | 실제 AWS 자원과 코드의 연결 상태, 반드시 보존 |
| Vagrant `%LOCALAPPDATA%\InterviewLab\vagrant` | Windows VM 실행 상태·복사한 소스·키 |
| Bastion `/opt/interview` | 실행 코드 복사본, 직접 편집 대신 원본을 수정하고 sync |
| Bastion `~/.local/share/interview-lab/web` | 계정·인증서·게시 백업, Git에 넣지 않음 |

문서는 README와 설치 2개·구성도·이 파일의 **5개**만 유지한다. 이전 계획·작업 기록·중복 검증 문서는 정리 전 백업 브랜치에 보존한다. `aws-snapshot.sh`는 Git 코드 내보내기 도구이므로 데이터 백업으로 오해하지 않는다.
