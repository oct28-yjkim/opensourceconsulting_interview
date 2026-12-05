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
  Git[Git의 이력서 YAML] --> CD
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

아래 순서로 **한 단계씩** 실행한다. 실패하면 출력된 원인을 해결한 뒤 그 단계부터 다시 실행한다.

| 순서 | 명령 | 설치하는 것 | 완료 기준 |
|---|---|---|---|
| 1 | `lab up` | VM 4대, SSH, Bastion의 Kubespray | `lab status`에서 모두 running |
| 2 | `lab cluster` | Kubernetes·containerd·Cilium | Kubernetes 노드 3대 Ready |
| 3 | `lab storage` | Rook·Ceph·RBD StorageClass | CephCluster와 resume-pool Ready |
| 4 | `lab platform` | PG·Keycloak·Argo CD·HTTPS | 각 workload 준비 완료, Gateway Programmed |
| 5 | `lab resume` | 로그인 설정·이력서 저장·Argo CD Application | resume Application Synced / Healthy |
| 6 | `lab monitoring` | 단일 Prometheus·Ceph 조회 주소 | Prometheus 준비 완료, 설정 검사 성공 |

Kubespray는 `vagrant/lab.json`의 버전·커밋으로 고정한다. Kubernetes·Cilium 옵션은 `kubespray/group_vars/k8s_cluster.yml`에 있다. Argo CD는 `codex/vagrant-lab` 브랜치의 `gitops/vagrant/resume`만 동기화한다. 인프라·Keycloak·Ceph 설치는 위 명령으로 수행한다.

이미 설치한 환경은 `lab status`, `lab check`부터 실행한다. 꺼진 VM은 `lab up`으로 켠다. `lab sync`는 변경된 설치 파일만 Bastion으로 복사한다. 서비스 설정을 바꾸려면 해당 설치 단계를 다시 실행한다. GitOps YAML 변경은 Git에 올리면 Argo CD가 반영한다.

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
| Application | resume Synced / Healthy |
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

새 체크아웃은 `apps/resume/index.html` 샘플을 사용한다. 실제 파일은 저장소의 `.local/resume-content/index.html`과 선택 사항인 `resume.pdf`에 둔다. 현재 PC에는 실제 파일이 준비되어 있다. `.local`은 Git에서 제외한다.

`lab resume`은 기존 파일과 내용이 다르면 중단한다. 의도적으로 교체할 때 `lab publish`를 실행하면 기존 파일을 Bastion에 비공개 백업한 후 새 파일을 올린다. HTML·PDF는 파일별로 교체되며 두 파일을 묶은 트랜잭션은 아니다. 브라우저 사용자에게 업로드 권한은 없다.

VM 종료는 `lab halt`, 다시 시작은 `lab up`이다. `.vagrant`, `.generated`, VM 디스크를 지우면 접속 정보나 데이터를 잃을 수 있다. Bastion의 비밀번호·인증서는 `~/.local/share/interview-lab/web`에 있다. 정기 외부 백업과 자동 인증서 갱신은 구현하지 않았다.

Ceph·PG·진입점은 단일 구성이라 해당 노드 장애 시 서비스가 멈출 수 있다. 이 저장소는 로컬 실습 범위다. 이전 구성과 작업 기록은 [백업 브랜치](https://github.com/oct28-yjkim/opensourceconsulting_interview/tree/codex/backup-before-minimal-20261205)에 보존한다.

각 파일이 왜 필요한지와 코드를 읽는 순서는 [코드 읽기](docs/code-reading.md)를 따른다.

면접 제출용 물리·논리 구성도, URL, ServiceAccount와 Vagrant·AWS 비교는 [구축 발표 문서](docs/resume-presentation.md)에 정리했다.
