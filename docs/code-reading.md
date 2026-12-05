# 실행 순서로 이해하는 구축 과정

처음에는 **상태 확인 → 필요한 작업 선택 → 결과 확인** 순서로 따라간다. 이미 설치된 환경에서 새 설치 명령을 다시 실행할 필요는 없다. 아래는 현재 PC 기준이며, 새 PC의 준비 사항은 [Vagrant 설치](vagrant.md)와 [AWS 설치](aws.md)를 따른다.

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

서버부터 새로 만드는 경우에만 이 순서를 사용한다. 준비 단계와 성공 조건까지 포함한 실제 작업은 [Vagrant 설치](vagrant.md), [AWS 설치](aws.md)를 따라 한 단계씩 진행한다.

```text
서버 만들기 → Kubernetes 설치 → bootstrap → Argo CD의 서비스 설치
```

Vagrant에서는 `lab up`이 서버와 설치 도구를 준비한다. 이어서 `lab cluster`를 실행하면 Kubernetes·Cilium 설치 후 bootstrap과 Argo CD 서비스 설치까지 연결된다. 마지막에 `lab check`로 확인한다.

AWS에서는 같은 작업을 다음처럼 나누어 실행한다. **AWS 인증과 PC 도구가 준비된 상태**에서 시작하며, 각 줄의 성공을 확인한 후 다음으로 넘어간다.

| 순서 | 실행할 명령 또는 작업 | 다음 단계로 넘어갈 기준 |
|---|---|---|
| 1. 사전 준비 | `bash scripts/aws-preflight.sh` → `bash scripts/aws-prepare.sh` → `.venv/bin/python scripts/aws-images.py` | 계정·할당량·도구·ARM64 이미지 검사 성공 |
| 2. 계획 검토 | `bash scripts/aws-plan.sh` 후 `.tools/bin/terraform -chdir=infra show ../.local/aws.tfplan` | 계정·리전·관리자 IP·생성 자원을 확인 |
| 3. 서버 생성 | `bash scripts/aws-apply.sh` | EC2 4대 status OK. 이 단계부터 자원 비용 발생 |
| 4. 클러스터 설치 | `bash scripts/aws-cluster.sh` | Kubernetes 노드 3대 Ready |
| 5. 주소 반영 | [AWS 설치 4단계](aws.md#4-kubernetes-설치와-주소-연결)의 GitOps 주소 수정 후 commit·push | 새 공인 IP와 Git의 설정이 일치 |
| 6. 관리 환경 준비 | `bash scripts/aws-runtime.sh` | Bastion 도구·접속·클러스터 검사 성공 |
| 7. 서비스 설치 | `bash scripts/aws-lab.sh bootstrap` | Argo CD 세 앱과 전체 기능 검사 성공 |

여기서 **bootstrap**은 Argo CD가 일을 시작할 수 있도록 비밀번호·인증서·Argo CD 자체와 상위 앱을 준비하는 단계다. Ceph·PG·Keycloak을 모두 개별 스크립트로 설치하는 단계가 아니다.

Argo CD의 `lab` 앱은 먼저 `platform`을 준비시키고, 그다음 `resume`을 등록한다. platform 내부에서는 Ceph → 저장소 → PG → Keycloak → 계정 설정 → Prometheus·Dashboard 검사 순서로 진행한다. resume은 저장 공간을 준비한 뒤 빈 곳에만 샘플을 넣고 웹·로그인 프록시를 실행한다. 앞 단계가 준비되어야 다음 단계가 진행되며, 이 순서를 정한 숫자가 **sync wave**다.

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
