# 실행 순서로 이해하는 구축 과정

새 설치는 **1번 실행 환경 선택 → 3번 새 설치**, 이미 설치된 환경은 **1번 → 2번 상태 확인 → 4번 필요한 변경** 순서로 따라간다. 아래는 현재 PC 기준이며, 새 PC의 준비 사항은 [Vagrant 설치](vagrant.md)와 [AWS 설치](aws.md)를 따른다.

## 1. 실행할 환경을 고른다

Vagrant 최종본은 `codex/vagrant-lab`, AWS 최종본은 `codex/aws-kubespray`다. `main`은 아직 두 구성을 합친 상태가 아니다.

**Vagrant는 Windows PowerShell에서** 아래 함수를 한 번 정의한다. `lab`은 설치된 프로그램 이름이 아니라, 긴 PowerShell 실행 명령을 짧게 부르는 함수다.

```powershell
$labScript = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
function lab { powershell.exe -NoProfile -ExecutionPolicy Bypass -File $labScript @args }
lab help
```

**AWS는 WSL Ubuntu 터미널에서** 실행 폴더로 이동한다.

```bash
cd /home/yjkim/work/opensourceconsulting_interview-aws
git branch --show-current
```

출력은 `codex/aws-kubespray`여야 한다. 같은 이름의 파일이 있어도 두 환경의 내용이 다를 수 있으므로 해당 폴더에서 실행한다.

## 2. 지금 설치된 상태부터 확인한다

Vagrant는 PowerShell에서 다음을 실행한다.

```powershell
lab status
# VM 4대가 running일 때 확인한다.
lab check
```

VM이 꺼져 있으면 `lab up`으로 시작한 뒤 확인한다. `up`은 VM 시작과 provisioning을 수행하며, Kubernetes 전체 설치는 별도 `cluster` 명령이다. `check`는 실행 코드를 동기화한 뒤 클러스터 상태를 조회한다.

AWS는 WSL에서 다음을 실행한다. 이 단계에는 기존 SSH 키와 접속 설정이 필요하다.

```bash
bash scripts/aws-lab.sh status
bash scripts/aws-lab.sh verify
```

노드 3대가 `Ready`, 사용하는 PVC가 `Bound`인지 확인한다. Argo CD 화면에서는 `lab`, `platform`, `resume`이 `Synced / Healthy`여야 한다. `Synced`는 Git 선언과 실제 자원이 맞는 상태이고, `Healthy`는 자원이 준비된 상태다. 모두 정상이라면 설치를 반복하지 않고 브라우저에서 로그인과 이력서 열람을 확인한다. 주소·계정 위치는 각 환경의 설치 문서에 있다.

## 3. 새 환경은 이 순서로 만든다

서버부터 새로 만드는 경우에만 이 순서를 사용한다. **직접 실행**은 내가 터미널에서 입력하거나 설정을 고치는 일이다. **자동 진행**은 그 명령 안에서 도구가 이어서 수행하는 일이다. 자동 진행 항목의 내부 스크립트를 별도로 실행하지 않는다.

```text
직접 명령 입력 → 자동 작업과 준비 대기 → 명령 종료·결과 확인 → 다음 직접 단계
```

### Vagrant: 직접 실행할 것은 무엇인가

위의 PowerShell 함수를 준비한 뒤 다음 순서로 진행한다. 자동 작업의 세부 순서와 실패 시 확인 위치는 [Vagrant 설치](vagrant.md)에 있다.

| 직접 단계 | 내가 실행하거나 확인할 일 | 명령이 자동으로 진행하는 일 |
|---|---|---|
| 1. 서버 준비 | `lab up` 성공 후 `lab status`로 VM 4대 running 확인 | 소스·SSH 키 준비 → VM 생성 → OS·시간 동기화 → Bastion의 Kubespray 도구 준비 |
| 2. 클러스터와 서비스 설치 | `lab cluster` | inventory 생성 → Kubernetes·Cilium → bootstrap → Argo CD platform → resume → 계정 파일·CA를 PC에 저장 |
| 3. 접속 확인 | `lab check`, 실습 CA 신뢰 등록, 브라우저 로그인 | check는 코드 동기화와 상태 조회를 수행. CA 신뢰 등록과 브라우저 로그인은 직접 진행 |

새 설치의 `lab cluster`에는 bootstrap이 포함되어 있다. 성공한 뒤 `lab bootstrap`을 추가로 실행할 필요는 없다. 명령이 오류로 끝나면 해당 단계를 해결한 뒤 계속한다.

### AWS: 명령 사이의 직접 작업도 구분한다

AWS 인증과 PC 준비는 [AWS 설치 1단계](aws.md#1-실행-위치와-aws-인증-확인)에서 진행한다. 아래 명령은 WSL에서 **각각 직접 실행**한다. 한 명령이 다음 행의 명령까지 호출하지는 않는다.

| 직접 단계 | 내가 실행하거나 확인할 일 | 명령이 자동으로 진행하는 일 |
|---|---|---|
| 1. 사전 조회 | `bash scripts/aws-preflight.sh` | 계정·할당량·AMI·단가 조회 |
| 2. 도구 준비 | `bash scripts/aws-prepare.sh` | PC 도구·Python 환경·SSH 키·Terraform 초기화 |
| 3. 이미지 검사 | `.venv/bin/python scripts/aws-images.py` | ARM64 지원 검사·검사 결과 저장 |
| 4. 계획 검토 | `bash scripts/aws-plan.sh` 후 계획 내용을 직접 검토 | 입력값·생성 계획 작성과 자원 수 검사. 적용은 하지 않음 |
| 5. 서버 생성 | `bash scripts/aws-apply.sh` | Terraform 적용 → 출력 저장 → EC2 4대 status OK 대기. 여기부터 자원 비용 발생 |
| 6. 클러스터 설치 | `bash scripts/aws-cluster.sh` | inventory 생성 → 접속 검사 → Kubespray로 Kubernetes·Cilium 설치 |
| 7. 주소 연결 | [새 IP를 GitOps에 수정하고 commit·push](aws.md#4-kubernetes-설치와-주소-연결) | 주소 수정·게시를 대신하는 자동 단계는 없음 |
| 8. 실행 환경 준비 | `bash scripts/aws-runtime.sh` | 코드 조립·복사 → Bastion 도구·접속 설정 → 클러스터 검사 |
| 9. 서비스 설치 | `bash scripts/aws-lab.sh bootstrap` | 디스크·시간 검사 → Secret·최초 공인 TLS·Argo CD → platform → resume → 전체 기능 검사 |
| 10. 외부 확인 | `.venv/bin/python scripts/aws-external-check.py`, PC 브라우저 로그인 | 외부 검사 명령은 TLS·관리 포트 공개 여부 확인. 브라우저 로그인은 직접 진행 |

특히 `aws-cluster.sh`는 Kubernetes 설치에서 끝난다. `aws-runtime.sh`도 서비스 설치를 시작하지 않는다. **AWS에서는 bootstrap을 별도 명령으로 실행해야 한다.** 반대로 최초 인증서 발급과 설치 직후의 전체 기능 검사는 bootstrap 안에 포함되어 있어 정상 완료 후 반복할 필요가 없다.

### Argo CD에 넘어간 뒤의 자동 순서

bootstrap은 비밀번호·인증서·Argo CD와 상위 `lab` 앱을 준비한다. 그다음은 클러스터의 Argo CD가 아래 순서를 진행한다.

1. `platform`: Rook·CSI → Ceph → 풀·PVC·Gateway → PG → Keycloak → 계정 설정 → Prometheus·Dashboard 검사.
2. platform의 준비와 설정 Job 성공을 확인한 뒤 `resume` 등록.
3. `resume`: PVC 준비 → 비어 있을 때 샘플 HTML 입력 → 웹·로그인 프록시 시작.

앞 단계의 준비를 기다리도록 정한 번호가 **sync wave**다. 세부 번호는 [구성도의 설치 순서](architecture.md#gitops-설치-순서)에 있다. 실제 이력서·PDF 교체는 자동 설치에 포함되지 않으며, 아래의 게시 절차로 별도 진행한다.

## 4. 설치 후 변경할 때는 작업에 맞는 명령만 쓴다

**서비스 설정을 바꾼 경우:** GitOps YAML을 수정하고 해당 환경 브랜치에 commit·push한다. Argo CD가 원격 Git을 읽어 반영하므로 PC에서 파일을 저장한 것만으로는 적용되지 않는다. Argo CD 화면에서 해당 앱의 Sync 결과를 확인한다.

**Bastion의 설치 코드를 바꾸고 bootstrap을 다시 실행할 경우:** 다음 명령을 사용한다. 기존 계정과 PVC를 재사용하면서 설치 준비 상태를 다시 맞춘다.

```powershell
# Vagrant · Windows PowerShell
lab bootstrap
```

```bash
# AWS · WSL Ubuntu
bash scripts/aws-sync-runtime.sh
bash scripts/aws-lab.sh bootstrap
```

Vagrant의 `bootstrap`은 코드 동기화까지 포함한다. AWS는 `aws-sync-runtime.sh`가 코드를 복사하고, 다음 명령이 그 코드를 실행한다. 코드만 복사하려면 Vagrant는 `lab sync`, AWS는 `aws-sync-runtime.sh`까지만 실행한다.

**실제 이력서를 교체할 경우:** 설치 문서에 따라 비공개 파일을 준비한 뒤 Vagrant는 `lab publish`, AWS는 `bash scripts/aws-lab.sh resume-publish`를 실행한다. 이 명령은 기존 파일을 백업하고 내용을 교체한다. 일반 GitOps 동기화는 기존 이력서를 덮어쓰지 않는다.

## 5. 결과가 이상하면 멈춘 단계부터 확인한다

| 보이는 현상 | 먼저 확인할 곳 |
|---|---|
| VM 또는 EC2가 시작되지 않음 | Vagrant 상태 또는 Terraform·EC2 상태 |
| 노드가 Ready가 아님 | Kubespray 오류와 kube-system Pod |
| platform 설치가 멈춤 | Argo CD platform의 실패 자원·Job. resume보다 먼저 해결 |
| 웹이 로그인 뒤 열리지 않음 | Keycloak·로그인 프록시·resume-web Pod |
| Ceph 그래프가 비어 있음 | Prometheus Pod·수집 대상과 Dashboard 연결 |

Kubernetes 안을 볼 때는 관리 서버인 Bastion에 들어간다. Vagrant는 PowerShell의 `lab ssh`, AWS는 WSL의 `bash scripts/aws-lab.sh ssh`를 사용한다. 접속한 **Bastion의 Linux 셸**에서 아래 순서로 확인한다.

```bash
kubectl -n argocd get applications
kubectl -n resume get pods,pvc
kubectl -n resume describe pods
kubectl -n resume logs deployment/resume-web --tail=50
```

`get`으로 상태를 찾고, `describe`의 Events에서 원인을 읽고, `logs`로 앱 오류를 본다. 위 예시는 이력서 앱 기준이다. PG·Keycloak 문제는 `keycloak`, Ceph·Prometheus 문제는 `rook-ceph` namespace에서 같은 순서로 확인한다. 확인이 끝나면 `exit`로 PC 터미널에 돌아온다.

AWS의 로그인·권한·그래프까지 확인하려면 PC의 WSL에서 `bash scripts/aws-lab.sh verify --deep`을 실행한다. 임시 네트워크 검사 Job을 사용하지만 기존 서비스 Pod를 재시작하지 않는다. 반면 `verify-persistence.py`는 Pod 재생성까지 수행하므로 평소 상태 확인 명령으로 사용하지 않는다.

## 6. 실행한 명령을 코드에서 따라간다

예를 들어 `bootstrap`을 이해하려면 다음 흐름만 먼저 읽는다.

1. **입력한 명령이 어디로 연결되는가?** Vagrant는 `lab.ps1`의 명령 분기, AWS는 `aws-lab.sh`의 `bootstrap` 분기를 찾는다.
2. **실제로 무엇을 준비하는가?** 연결된 `platform/install.py`의 `main()`을 위에서 아래로 읽는다. 디스크 확인 → 비밀값·인증서 준비 → Argo CD → 상위 앱 등록 순서다.
3. **그다음 누가 서비스를 만드는가?** 상위 앱이 읽는 `gitops/bootstrap/templates/applications.yaml`에서 platform과 resume의 경로·순서를 확인한다. 서비스 설치는 여기부터 Argo CD가 맡는다.

각 실행 파일 첫머리의 **역할·실행·입출력/영향** 주석을 읽고, 지금 실행한 흐름에 연결된 부분부터 확인한다. 실패를 만나면 출력된 오류와 관련된 함수로 돌아가면 된다.
