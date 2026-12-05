# 로그인해서 보는 이력서 서비스

Windows PC의 VM 4대에 Kubernetes를 설치하고, 로그인한 사용자에게 Ceph에 저장한 HTML·PDF를 제공하는 실습이다. PostgreSQL은 Keycloak 계정을 저장한다. 이력서 파일을 저장하는 DB가 아니다.

```mermaid
flowchart LR
  PC[브라우저] -->|HTTPS 8443| G[Cilium Gateway · worker1]
  G -->|/| A[OAuth2 Proxy · 로그인 확인]
  A --> N[Nginx · 이력서 제공]
  G -->|/auth| K[Keycloak]
  K --> PG[PostgreSQL]
  G -->|/argocd| CD[Argo CD]
  Git[Git의 platform·resume 선언] --> CD
  CD -. 플랫폼 배포 .-> K
  CD -. 플랫폼 배포 .-> PG
  CD -. 플랫폼 배포 .-> C
  CD -. 배포 .-> A
  CD -. 배포 .-> N
  G -->|/ceph-dashboard| D[Ceph Dashboard]
  D --> P[Prometheus]
  P -->|지표 수집| C[Ceph]
  N -->|읽기 전용| C
  PG -->|계정 데이터| C
  P -->|시계열 데이터| C
```

TLS는 Gateway에서 종료하며 내부 서비스에는 HTTP로 전달한다. Keycloak 로그인은 이력서와 Argo CD에 적용한다. Ceph Dashboard는 별도 관리자 계정으로 접속한다.

## VM과 저장소

| VM | IP | CPU / RAM | 역할 |
|---|---|---|---|
| cp1 | 192.168.56.10 | 2 / 3GiB | Kubernetes 제어, etcd |
| worker1 | 192.168.56.11 | 2 / 8GiB | Cilium 진입점, Argo CD, Ceph + 전용 디스크 20GiB |
| worker2 | 192.168.56.12 | 2 / 6GiB | 이력서, Keycloak, PG, Prometheus |
| bastion | 192.168.56.5 | 2 / 2GiB | Kubespray·kubectl 실행, 클러스터에는 미가입 |

PG 4Gi, 이력서 1Gi, Prometheus 1Gi PVC는 모두 `rook-resume-rbd` StorageClass를 사용한다. 용량은 할당 상한이며 실제 사용량과 다르다. 기존 worker2의 5GiB 디스크와 `postgres-data` PVC는 PG 이전 전 복구용으로 남아 있고 현재 PG는 `postgres-data-ceph`를 사용한다.

## 설치

Windows에 Vagrant·VirtualBox·OpenSSH Client가 필요하다. 현재 확인한 조합은 Vagrant 2.4.9 / VirtualBox 7.2.22다. VM 메모리 합계는 19GiB이므로 RAM 32GiB PC와 여유 디스크 80GiB를 기준으로 한다. 초기 설치에는 이미지 다운로드를 위한 인터넷이 필요하다.

Windows PowerShell에서 아래 함수를 한 번 정의한다. 경로는 **현재 PC의 정식 WSL 저장소**이며 다른 PC에서는 체크아웃 위치로 바꾼다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
function lab { powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab @args }
```

새 설치는 아래 두 명령으로 진행한다.

| 순서 | 명령 | 수행하는 것 |
|---|---|---|
| 1 | `lab up` | VM 4대와 Bastion의 Kubespray 준비 |
| 2 | `lab cluster` | Kubernetes·Cilium → Argo CD → platform → resume 자동 설치 |

**이미 설치한 현재 환경은 `lab bootstrap`으로 전환한다.** Kubespray를 다시 실행하지 않고 기존 이름·PVC·계정을 유지한 채 Argo CD에 플랫폼 관리를 넘긴다. `lab check`로 결과를 확인한다.

설치 단순화의 기준은 다음과 같다.

- Vagrant·Kubespray: 서버·OS·Kubernetes·Cilium·기본 DNS를 만든다.
- `platform/install.py`: 전용 디스크 검사, 기존 비밀번호·인증서 준비, Argo CD 최초 설치, 상위 `lab` Application 등록만 담당한다.
- Argo CD `platform`: Rook·CSI·Ceph·PG·Keycloak·Gateway·Prometheus를 설치한다. 계정·Dashboard 연결은 Sync Job으로 설정한다.
- Argo CD `resume`: 로그인 프록시·Nginx·읽기 전용 이력서 PVC를 관리한다. 빈 PVC에는 공개 샘플을 한 번만 넣는다.

### Sync wave와 준비 조건

상위 `lab`은 **wave 10의 platform이 Synced·Healthy이고 Sync Job까지 성공한 뒤**, wave 20의 resume을 등록한다. `Application` 사용자 정의 health 검사로 자식 상태를 전파한다. Application 이름만 순서대로 생성하는 방식으로는 이 준비 순서를 보장할 수 없다.

| Application | Wave | 설치 대상 / 다음 단계 조건 |
|---|---|---|
| platform | 0 | Rook·CSI 공식 차트, CRD·Operator 준비 |
| platform | 10 | CephCluster Ready |
| platform | 20 | Ceph 풀 Ready, StorageClass |
| platform | 25 | PG PVC Bound, Gateway·기본 Service·경로 |
| platform | 30 | PostgreSQL Ready |
| platform | 40 | Keycloak Ready, 로그인 경로 |
| platform | 45 → 50 | 설정 스크립트 → realm·클라이언트·사용자 설정 Job 성공 |
| platform | 60 | Prometheus Ready. Ceph FSID는 Secret의 해당 키에서 읽음 |
| platform | 65 → 70 | 설정 스크립트 → Dashboard의 Prometheus 연결 Job 성공 |
| resume | -10 → -5 → 0 | PVC·설정 → 기존 파일 보존/샘플 준비 Job → 웹·인증 프록시 |

작은 wave부터 시작하며, 앞 단계가 준비되지 않으면 다음 단계로 넘어가지 않는다. wave는 **Application 내부 순서**다. 서로 다른 Application의 순서는 상위 `lab`과 자식 health 검사로 연결한다. 설치 이후 두 Application은 각자의 Git 변경을 동기화하며, 매번 모든 서비스를 다시 설치하지 않는다.

플랫폼 자동 삭제는 꺼 두었다. PVC·Ceph에는 삭제 보호를 두고, 기존 데이터를 새 볼륨으로 교체하지 않는다. 비밀번호·TLS 개인키·실제 이력서는 공개 Git에 넣지 않는다. Secret 초기 주입과 개인 파일 게시만 비공개 작업으로 남긴다.

Kubespray 버전은 `vagrant/lab.json`, Kubernetes·Cilium 옵션은 `kubespray/group_vars/k8s_cluster.yml`, Argo CD 최초 설치 버전은 `vagrant/payload/platform/config.yaml`에 있다. Kubespray의 기본 Argo CD addon 대신 현재의 고정 버전·최소 자원 설정을 Kubespray 직후 자동 실행한다.

GitOps 설치 정의는 [상위 Application](gitops/bootstrap/templates/applications.yaml), [플랫폼](gitops/platform), [이력서](gitops/vagrant/resume)에 있다. `lab sync`는 설치 파일 복사만 한다. GitOps 변경은 `codex/vagrant-lab`에 push하면 Argo CD가 반영한다. 실패 시 해당 Application의 전체 Sync를 실행한다. 일부 리소스만 선택한 Sync에서는 설정 Hook이 실행되지 않으므로 초기 설치에 사용하지 않는다.

이 자동 설치 경로는 Vagrant 기준이다. AWS는 별도 브랜치의 기존 설치를 유지한다. 플랫폼 차트의 주소·포트·디스크 입력은 분리했지만, AWS 적용에는 관리 경로 제한과 공인 인증서 갱신을 포함한 별도 검증이 필요하다.

현재 Vagrant에서 `lab bootstrap` 전환과 세 Application의 Synced·Healthy, 설정 Job 성공을 확인했다. 전후 PVC 식별자·Ceph FSID·이력서 해시·DB 계정 수·비밀번호가 같았으며 로그인·PDF 열람과 Prometheus 수집도 확인했다. 빈 임시 볼륨에서 샘플 초기화·기존 파일 보존도 검사했다. VM을 삭제하고 처음부터 다시 만드는 전체 재설치는 수행하지 않았다.

## 접속과 점검

기본 주소는 **https://192.168.56.11:8443**이며 현재 PC에서 접근하는 host-only 주소다. 인터넷에 공개된 주소가 아니다.

| 경로 | 화면 | 계정 |
|---|---|---|
| `/` | 이력서 | `viewer` 또는 `operator` |
| `/argocd/` | 배포 상태 | Keycloak 로그인 `operator` 또는 로컬 `admin` |
| `/auth/admin/master/console/` | Keycloak 관리 | `lab-admin` |
| `/ceph-dashboard/` | Ceph·그래프 | Ceph의 `admin` |

비밀번호는 설치 시 생성한다. PC의 `%LOCALAPPDATA%\InterviewLab\vagrant\.generated\web-access.json`에서 본인만 확인한다. 같은 폴더의 `web-ca.crt`는 공개 CA 인증서다. 이 실습 인증서를 신뢰하려면 Windows PowerShell에서 **현재 사용자** 저장소에 등록한다.

```powershell
Import-Certificate -FilePath "$env:LOCALAPPDATA\InterviewLab\vagrant\.generated\web-ca.crt" -CertStoreLocation Cert:\CurrentUser\Root
```

`lab check`는 [check.sh](vagrant/payload/check.sh)의 `kubectl get` 명령을 그대로 실행한다. 설치나 로그인 검사를 수행하는 명령은 아니다.

| 확인 대상 | 정상 기준 |
|---|---|
| nodes / workloads | 노드 Ready, workload의 READY 수가 원하는 수와 같음 |
| PVC | 현재 사용하는 위 3개 PVC Bound, StorageClass `rook-resume-rbd` |
| Gateway / Route | Gateway Programmed=True, 각 Route의 Accepted·ResolvedRefs=True |
| CephCluster / pool | phase Ready. 단일 복제와 커널 인증키 호환에 따른 HEALTH_WARN은 남아 있음 |
| Application | lab·platform·resume 모두 Synced / Healthy, 마지막 Sync Succeeded |
| 웹 기능 | 로그아웃 상태에서 `/`·`/resume.pdf`가 로그인 요구 → viewer 로그인 후 열람 |
| 권한 | viewer는 Argo CD 관리 불가, operator는 관리 가능 |
| 그래프 | Ceph Dashboard에 용량·IOPS·지연 그래프 표시. 새 설치 후 수집까지 약 1분 대기 |

세부 상태와 장애 원인은 `lab ssh`로 Bastion에 들어가 확인한다. `describe`의 Conditions·Events를 먼저 읽고 해당 Pod 로그를 본다.

```bash
kubectl -n resume get pods
kubectl -n resume describe httproute resume
kubectl -n resume describe pod <Pod이름>
kubectl -n resume logs <Pod이름> --tail=50
```

## 이력서 교체와 종료

새 체크아웃은 `gitops/vagrant/resume/index.html` 샘플을 사용한다. 실제 파일은 저장소의 `.local/resume-content/index.html`과 선택 사항인 `resume.pdf`에 둔다. 현재 PC에는 실제 파일이 준비되어 있다. `.local`은 Git에서 제외한다.

자동 설치의 seed Job은 기존 파일을 변경하지 않는다. 실제 이력서로 교체할 때 `lab publish`를 실행하면 기존 파일을 Bastion에 비공개 백업한 후 새 파일을 올린다. HTML·PDF는 파일별로 교체되며 두 파일을 묶은 트랜잭션은 아니다. 브라우저 사용자에게 업로드 권한은 없다.

VM 종료는 `lab halt`, 다시 시작은 `lab up`이다. `.vagrant`, `.generated`, VM 디스크를 지우면 접속 정보나 데이터를 잃을 수 있다. Bastion의 비밀번호·인증서는 `~/.local/share/interview-lab/web`에 있다. 정기 외부 백업과 자동 인증서 갱신은 구현하지 않았다.

Ceph·PG·진입점은 단일 구성이라 해당 노드 장애 시 서비스가 멈출 수 있다. 이 저장소는 로컬 실습 범위다. 이전 구성과 작업 기록은 [백업 브랜치](https://github.com/oct28-yjkim/opensourceconsulting_interview/tree/codex/backup-before-minimal-20261205)에 보존한다.

각 파일이 왜 필요한지와 코드를 읽는 순서는 [코드 읽기](docs/code-reading.md)를 따른다.

면접 제출용 물리·논리 구성도, URL, ServiceAccount와 Vagrant·AWS 비교는 [구축 발표 문서](docs/resume-presentation.md)에 정리했다.
