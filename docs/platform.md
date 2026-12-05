# 플랫폼 구조·접속·TLS

설치와 점검 명령은 [단계별 실행 절차](vagrant.md)를 따른다. 이 문서는 현재 로컬 구성과 각 서비스의 역할을 설명한다.

## 배치와 요청 흐름

| VM | IP | vCPU / RAM | 역할 |
|---|---|---|---|
| cp1 | 192.168.56.10 | 2 / 3GiB | Kubernetes API·etcd |
| worker1 | 192.168.56.11 | 2 / 8GiB | Cilium Gateway·Argo CD·Ceph MON/MGR/OSD |
| worker2 | 192.168.56.12 | 2 / 6GiB | Keycloak·PG·이력서·RBD controller·Prometheus |
| bastion | 192.168.56.5 | 2 / 2GiB | Kubespray·kubectl·설치/검증 스크립트 |

```mermaid
flowchart LR
    U["브라우저"] -->|"HTTPS :8443"| G["Worker 1 · Cilium Gateway"]
    G -->|"/"| O["Worker 2 · OAuth2 Proxy"]
    O --> N["Nginx · service-resume"]
    O -. "OIDC + PKCE" .-> K["Keycloak"]
    G -->|"/auth"| K
    G -->|"/argocd"| A["Argo CD"]
    A -. OIDC .-> K
    K --> P["PostgreSQL · Worker 2"]
    P -->|"RBD PVC 4Gi"| C["Ceph · Worker 1"]
    N -->|"readOnly · RBD PVC 1Gi"| C
    G -->|"/ceph-dashboard"| D["Ceph Dashboard"]
    D --> M["Prometheus · Worker 2"]
    M -->|"RBD PVC 1Gi"| C
```

Ceph는 Worker 1의 전용 20GiB VDI를 사용한다. Worker 2의 기존 5GiB 디스크는 PG 이전 시점의 복구용으로 남아 있으며 현재 PG Pod에 연결하지 않는다. VM 사양과 디스크 선언은 `vagrant/lab.json`이 원본이다.

## 접속과 계정

| 서비스 | URL | 사용자 |
|---|---|---|
| 이력서 | https://192.168.56.11:8443/ | `viewer` 또는 `operator` |
| Argo CD | https://192.168.56.11:8443/argocd/ | Keycloak 로그인 `operator`, 또는 로컬 `admin` |
| Keycloak 관리 | https://192.168.56.11:8443/auth/admin/master/console/ | `lab-admin` |
| Ceph Dashboard | https://192.168.56.11:8443/ceph-dashboard/ | Ceph 자체 계정 `admin` |

비밀번호는 `%LOCALAPPDATA%\InterviewLab\vagrant\.generated\web-access.json`에서 확인한다. 항목 이름은 `resume_viewer`, `argocd_keycloak_login`, `argocd_local`, `keycloak_admin`, `ceph_admin`이다. 공개 문서·검증 출력에 비밀번호를 기재하지 않는다.

`viewer`는 이력서만 열람한다. `operator`는 `argocd-admins` 그룹으로 Argo CD 관리 권한을 받는다. `lab-admin`은 Keycloak master realm 관리자다. Ceph Dashboard에는 별도의 Ceph 로그인이 적용되어 있다.

주소는 host-only IP이므로 현재 PC에서 접근한다. 인터넷 공개, 공유기 포워딩, VPN, AWS 자원은 이 로컬 구성에 포함되지 않는다. Windows HTTPS 포워딩 18443도 있지만 OIDC issuer·callback은 위 IP:8443에 고정되어 있으므로 웹 접속은 표의 주소를 사용한다.

## TLS와 네트워크 경계

TLS termination은 Cilium Gateway에서 수행한다. 내부 HTTP 서비스와 상호 TLS는 별개이며 현재 내부 서비스 통신은 HTTP다. `/auth`, `/argocd`, `/ceph-dashboard` 경로를 이력서 `/`보다 우선 처리한다.

도메인 대신 실습 전용 로컬 CA와 IP SAN 인증서를 사용한다. 브라우저 신뢰 경고를 없애려면 공개 CA 인증서를 확인한 뒤 Windows 현재 사용자 저장소에 등록한다. 스크립트는 신뢰 저장소를 자동 변경하지 않는다.

```powershell
Import-Certificate -FilePath "$env:LOCALAPPDATA\InterviewLab\vagrant\.generated\web-ca.crt" -CertStoreLocation Cert:\CurrentUser\Root
```

CA 개인키는 Bastion에만 보관한다. 서버 인증서 90일·CA 365일이며 자동 갱신은 없다. 만료가 임박하거나 IP가 달라지면 설치기가 중단하므로 기존 CA·자격 증명을 보존하고 별도로 갱신한다.

PG는 ClusterIP 5432이며 같은 namespace의 Keycloak Pod만 접근하도록 NetworkPolicy를 적용한다. Keycloak은 Cilium ingress 경로를 사용하고 관리 health 포트는 공개하지 않는다. Argo CD 익명 API 접근은 차단한다. 이력서의 인증 우회 차단과 읽기 전용 범위는 [접근 권한 문서](resume.md)를 참고한다.

## 버전과 구성 소유자

| 구성요소 | 고정 버전 | 설정·적용 주체 |
|---|---|---|
| Kubespray | v2.32.0 + commit 고정 | `vagrant/lab.json`, Bastion |
| Kubernetes / containerd | 1.36.4 / 2.3.5 | Kubespray |
| Cilium / Gateway API | 1.20.2 / 1.6.2 | `kubespray/group_vars/k8s_cluster.yml` |
| Argo CD | 3.6.4 | `platform/config.yaml`, platform 설치기 |
| Keycloak | 26.8.2 | platform 설치기 |
| PostgreSQL | 17.12-bookworm | platform 설치기, Ceph PVC 4Gi |

Argo CD는 server·repo-server·application-controller·Redis 각 1개를 실행한다. 직접 OIDC를 사용하며 Dex·ApplicationSet·Notifications 컨트롤러는 실행하지 않는다. Argo CD가 관리하는 범위는 이력서 Application이며 Ceph·Keycloak·PG·Prometheus의 설치는 별도 스크립트가 담당한다.

## 데이터와 재실행

비밀값 원본은 Bastion의 `~/.local/share/interview-lab/web/`에 폴더 0700·파일 0600으로 보관한다. 재실행은 기존 값을 사용한다. 클러스터에 Secret이 있는데 로컬 비밀값 원본을 잃었으면 임의로 재생성하지 않고 중단한다.

Keycloak 사용자·realm·client 데이터는 `keycloak/postgres-data-ceph`에 저장한다. 이력서·Prometheus와 같은 `rook-resume-rbd` SC를 쓰되 PVC·RBD 이미지·파일시스템은 각각 독립적이다. [이전 검증·백업 기록](postgres-ceph.md)을 참고한다.

`Retain`은 PVC 삭제 뒤 PV 데이터 보존 정책이며 VM 디스크 삭제를 막지는 않는다. 단일 Ceph·PG·진입점 장애는 로그인과 서비스에 영향을 준다. 평소 중단은 `halt`, 재시작은 `up`과 상태 확인으로 수행한다.
