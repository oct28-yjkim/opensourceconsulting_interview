# Vagrant 설치와 확인

대상은 `codex/vagrant-lab` 브랜치다. Windows PowerShell에서 실행하며, 설치 도구는 Bastion 안에서 동작한다. 명령이 실패하면 다음 단계로 넘어가기 전에 출력된 첫 오류를 확인한다.

## 1. 소스와 PC 준비

현재 PC에서는 WSL의 `/home/yjkim/work/opensourceconsulting_interview`를 사용한다. 새 PC라면 WSL Ubuntu에서 해당 브랜치를 받는다.

```bash
mkdir -p ~/work
git clone --branch codex/vagrant-lab https://github.com/oct28-yjkim/opensourceconsulting_interview.git ~/work/opensourceconsulting_interview
```

Windows에 Vagrant·VirtualBox·OpenSSH Client가 필요하다. 현재 환경의 조합은 Vagrant 2.4.9 / VirtualBox 7.2.22이며 VM 메모리 합계는 19GiB다. PC RAM 32GiB와 여유 디스크 80GiB를 기준으로 준비한다. 첫 실행에는 다운로드용 인터넷이 필요하다.

Windows PowerShell에서 확인하고 실행 함수를 만든다. 다른 PC에서는 `$labScript`의 WSL 사용자 경로를 바꾼다.

```powershell
vagrant --version
ssh -V
$labScript = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
Test-Path -LiteralPath $labScript
function lab { powershell.exe -NoProfile -ExecutionPolicy Bypass -File $labScript @args }
lab help
```

완료 기준: 도구 버전과 도움말이 표시되고 `Test-Path`가 `True`다. 이 함수는 현재 PowerShell 창에서만 유효하다.

## 2. VM 만들기

```powershell
lab up
lab status
```

`vagrant/lab.ps1`이 소스를 Windows 실행 폴더로 복사하고 `Vagrantfile`이 VM 4대를 만든다. 각 VM에서 `scripts/common.sh`, Bastion에서 `scripts/bastion.sh`와 `payload/setup-kubespray.sh`가 실행된다. 여기까지는 **VM·SSH·Kubespray 도구 준비**이며 Kubernetes 설치는 다음 단계다.

완료 기준: bastion·cp1·worker1·worker2가 모두 `running`이다. 사양과 IP는 `vagrant/lab.json`에서 정한다. VM 상태·키가 있는 `%LOCALAPPDATA%\InterviewLab\vagrant`를 유지한다.

## 3. Kubernetes부터 앱까지 설치

```powershell
lab cluster
```

호출 순서는 다음과 같다.

```text
lab.ps1 → Bastion의 /opt/interview/cluster.sh
        → render-inventory.py → Kubespray cluster.yml
        → platform/install.py → Argo CD lab → platform → resume
```

`render-inventory.py`는 `lab.json`의 주소를 Ansible inventory로 바꾼다. Bastion의 `/opt/interview/inventory/hosts.json`이 생성 결과다. Kubernetes·Cilium 설치 후 bootstrap이 전용 디스크·시간을 검사하고 Secret·실습용 TLS 인증서·Argo CD를 준비한다. 서비스는 Argo CD가 [설치 순서](architecture.md#gitops-설치-순서)에 따라 만든다.

완료 기준: 설치 명령이 성공하고 아래 점검에서 세 Application이 `Synced / Healthy`다. 디스크 검사 실패 시 디스크를 강제로 초기화하지 말고 `lab.json`과 실제 연결 상태부터 비교한다.

## 4. 설치 상태 확인

```powershell
lab check
```

이 명령은 실행 코드를 먼저 동기화한 뒤 `payload/check.sh`의 상태 조회를 수행한다. 로그인·PDF 열람까지 자동 검사하는 명령은 아니다.

| 확인 대상 | 정상 기준 |
|---|---|
| 노드 | cp1·worker1·worker2 `Ready` |
| 앱 | `lab`, `platform`, `resume`이 `Synced / Healthy`, 마지막 Sync `Succeeded` |
| Pod | 실행할 Pod가 Ready, 설치 Job은 Completed |
| 저장소 | PG 4Gi·이력서 1Gi·Prometheus 1Gi PVC가 Bound, SC는 `rook-resume-rbd` |
| Gateway | Programmed=True, HTTPRoute의 Accepted·ResolvedRefs=True |
| Ceph | CephCluster Ready. 단일 복제 등 실습 구성의 HEALTH_WARN은 별도 확인 |

실패 원인은 Bastion에서 확인한다.

```powershell
lab ssh
```

```bash
# 이제 Bastion의 Linux 셸이다.
kubectl -n argocd get applications
kubectl -n keycloak get pods,pvc
kubectl -n resume get pods,pvc
kubectl -n rook-ceph get cephcluster,pods,pvc
kubectl get events -A --sort-by=.lastTimestamp
```

실패한 리소스의 `describe`에서 Conditions·Events를 보고 해당 Pod의 `logs`를 확인한다. 초기 설치 Hook을 다시 실행할 때는 해당 Application의 전체 Sync를 사용한다. 리소스 일부만 고르는 Sync는 Hook을 실행하지 않는다.

## 5. 브라우저 접속

기본 주소는 **https://192.168.56.11:8443**이다. PC와 VM 사이의 host-only 주소이며 인터넷 공개 주소가 아니다.

| 주소 끝부분 | 용도 | 계정 |
|---|---|---|
| `/` | 이력서 | `viewer` 또는 `operator` |
| `/argocd/` | 배포 상태 | Keycloak SSO `operator` |
| `/auth/admin/master/console/` | Keycloak 관리 | `lab-admin` |
| `/ceph-dashboard/` | Ceph·그래프 | Ceph `admin` |

비밀번호는 `%LOCALAPPDATA%\InterviewLab\vagrant\.generated\web-access.json`에서 본인만 확인한다. 실습 CA를 신뢰하려면 Windows PowerShell에서 다음을 실행한다. 현재 Windows 사용자의 신뢰 저장소가 변경된다.

```powershell
Import-Certificate -FilePath "$env:LOCALAPPDATA\InterviewLab\vagrant\.generated\web-ca.crt" -CertStoreLocation Cert:\CurrentUser\Root
```

로그아웃 상태의 `/`와 `/resume.pdf`가 로그인으로 이동하는지 확인한다. `viewer`로 이력서를 열고, Argo CD는 로그아웃 후 `operator`로 로그인한다. Ceph Dashboard는 지표 수집 후 용량·IOPS·지연 그래프를 확인한다. 빈 설치의 샘플은 HTML만 제공하므로 실제 PDF 게시 전에는 PDF 열람을 완료 기준으로 삼지 않는다.

## 6. 실제 이력서 게시

소스 저장소의 `.local/resume-content/index.html`과 선택 사항인 `resume.pdf`를 준비한다. 이 경로는 Git에서 제외된다.

```powershell
lab publish
```

`resume/publish.py`가 기존 파일을 Bastion에 백업하고 PVC 내용을 교체한다. HTML·PDF는 파일별 교체이며 묶음 트랜잭션이 아니다. 웹에서는 읽기만 허용한다. 일반 Argo CD Sync의 seed Job은 이미 저장된 파일을 덮어쓰지 않는다.

## 기존 환경에서 필요한 명령

| 목적 | 명령 | 바뀌는 것 |
|---|---|---|
| VM 재기동 | `lab up` | VM 시작 및 provisioning 재실행 |
| 실행 코드만 갱신 | `lab sync` | Windows·Bastion 소스 복사, 소유한 구형 코드 정리 |
| bootstrap 재실행 | `lab bootstrap` | Secret·TLS·Argo CD·상위 앱 준비, 기존 계정·PVC 재사용 |
| 상태 조회 | `lab check` | 코드 동기화 후 Kubernetes 조회 |
| 안전 종료 | `lab halt` | VM 종료, 디스크 보존 |

Kubernetes 설정 변경을 의도하지 않았다면 기존 환경에서 `lab cluster`를 반복할 필요가 없다. 서비스 YAML 변경은 `codex/vagrant-lab`에 반영하고 Argo CD에서 확인한다.

비밀번호·인증서는 Bastion `~/.local/share/interview-lab/web`에 있다. 기존 worker2의 5GiB 디스크와 `postgres-data` PVC는 이전 전 복구용이며, 현재 PG는 Ceph의 `postgres-data-ceph`를 사용한다. VM 디스크·`.vagrant`·`.generated`를 삭제하는 것은 종료 절차가 아니다. 정기 외부 백업과 로컬 인증서 자동 갱신은 별도 구현 대상이다.
