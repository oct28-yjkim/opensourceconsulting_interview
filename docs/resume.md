# 이력서·PDF 열람·Rook-Ceph 실습

2026-12-05 현재 Vagrant의 기존 Kubernetes 위에 배포했다. Git에는 실제 경력·학력·연락처를 포함하지 않는 **실습용 샘플**만 보관한다. 실제 이력서는 Git에서 제외한 `.local/resume-content`에서 읽어 로그인 웹사이트에 별도로 게시한다. `service-resume`은 이력서 웹 Pod가 사용하는 **Kubernetes ServiceAccount 이름**이며, 애플리케이션 이름이나 사람이 로그인하는 계정 이름이 아니다.

## 접속

| 서비스 | URL | 계정 / 접속 정보 파일의 키 |
|---|---|---|
| 이력서 | https://192.168.56.11:8443/ | `viewer` / `resume_viewer` |
| Argo CD | https://192.168.56.11:8443/argocd/ | Keycloak 로그인 `operator` / `argocd_keycloak_login` |
| Keycloak 관리 | https://192.168.56.11:8443/auth/admin/master/console/ | `lab-admin` / `keycloak_admin` |
| Ceph Dashboard | https://192.168.56.11:8443/ceph-dashboard/ | Ceph 자체 로그인 `admin` / `ceph_admin` |

비밀번호는 다음 로컬 파일에 있고 Git에 저장하지 않는다.

```text
C:\Users\se4of\AppData\Local\InterviewLab\vagrant\.generated\web-access.json
```

이 주소는 **현재 PC에서 접근하는 VirtualBox host-only IP**다. 인터넷 공개·공유기 포워딩·VPN·AWS는 아직 구성하지 않았다. Cilium은 요청을 라우팅하지만 자체적으로 공인 IP를 만들지는 않는다. 로컬 CA 인증서 경고와 선택적 신뢰 등록 방법은 [플랫폼 가이드](platform.md#https-인증서)를 따른다. SSO에는 `127.0.0.1:18443` 대신 위의 고정 주소를 사용한다.

`viewer`는 이력서만 열람한다. `operator`는 이력서 열람과 Argo CD 관리를 할 수 있다. Ceph Dashboard는 Keycloak SSO와 연결하지 않았으며 별도 Ceph 관리자 로그인을 사용한다. 화면의 사이트 로그아웃은 이력서 쿠키와 해당 Keycloak SSO 세션을 종료한다.

## 물리 배치

```mermaid
flowchart TB
    HOST["Windows PC · 32 GiB<br/>Vagrant + VirtualBox"]
    HOST --> CP["cp1 · .10<br/>2 vCPU / 3 GiB<br/>API server · etcd"]
    HOST --> W1["worker1 · .11<br/>2 vCPU / 8 GiB<br/>Cilium Gateway · Argo CD<br/>Rook · Ceph MON/MGR/OSD"]
    HOST --> W2["worker2 · .12<br/>2 vCPU / 6 GiB<br/>Keycloak · PostgreSQL<br/>OAuth2 Proxy · Nginx · RBD controller<br/>Prometheus"]
    HOST --> B["bastion · .5<br/>2 vCPU / 2 GiB<br/>Kubespray · kubectl · 설치 스크립트"]
    W1 --> D1["전용 20 GiB VDI<br/>Ceph BlueStore · 단일 OSD"]
    W2 --> D2["이전 5 GiB VDI 보존<br/>PG 이전 시점 복구용 · 현재 미사용"]
    W2 -->|"PG·이력서·Prometheus RBD PVC"| D1
    B -. SSH .-> CP
    B -. SSH .-> W1
    B -. SSH .-> W2
```

주소는 `192.168.56.0/24` 대역이다. VM 메모리 배정 합계는 19 GiB이고 Bastion은 Kubernetes 노드가 아니다. RBD node plugin은 두 Worker에서 실행한다. cp1은 메모리 여유가 작아 추가 애플리케이션을 배치하지 않는다.

## 요청·인증·저장 흐름

```mermaid
flowchart LR
    U["브라우저"] -->|"HTTPS :8443"| G["Cilium Gateway<br/>TLS termination"]
    G -->|"/"| O["OAuth2 Proxy<br/>resume-viewers 그룹 확인"]
    G -->|"/auth"| K["Keycloak"]
    O -. "OIDC + PKCE" .-> K
    K --> P["PostgreSQL<br/>별도 RBD PVC 4 GiB"]
    O --> N["Nginx<br/>ServiceAccount: service-resume"]
    N -->|"readOnly"| V["PVC resume-content · 1 GiB<br/>RBD · ext4"]
    V --> C["Ceph resume-pool<br/>Worker 1 · 복제본 1"]
    P --> C
    G -->|"/argocd"| A["Argo CD"]
    A -. OIDC .-> K
    A -->|"GitOps 동기화"| N
    G -->|"/ceph-dashboard"| D["Ceph Dashboard<br/>자체 관리자 로그인"]
    D --> PR["Prometheus · Worker 2<br/>기존 Ceph 지표 수집"]
    REPO["GitHub<br/>codex/vagrant-lab"] --> A
```

HTTPS는 Gateway에서 종료한다. Gateway 뒤 서비스 통신은 내부 HTTP이며 상호 TLS는 구성하지 않았다. 경로 우선순위에 따라 `/auth`, `/argocd`, `/ceph-dashboard`는 이력서의 `/` 경로보다 먼저 선택된다.

## 수정·삭제 방지 범위

- 이력서 Nginx는 `resume` namespace의 `service-resume` ServiceAccount를 사용한다. API 토큰 자동 마운트를 끄고 RoleBinding을 부여하지 않는다.
- PVC와 컨테이너 마운트를 모두 `readOnly: true`로 설정한다. 컨테이너 루트도 읽기 전용이고 비루트 UID 101로 실행한다. 초기 파일 권한은 `0444`다.
- Nginx가 이력서에 대한 POST·PUT·DELETE를 거부한다. 업로드·편집·삭제 API는 없다.
- NetworkPolicy가 `resume-web`에 대한 접근을 같은 namespace의 인증 프록시로 한정한다. 프록시도 Cilium ingress에서만 접근하도록 제한한다.
- Argo CD는 PVC의 자동 prune·Application 삭제에 따른 삭제를 방지한다. StorageClass는 `Retain`이다.

이는 **일반 열람자와 웹 컨테이너에 대한 보호**다. 클러스터 관리자, VM 관리자, GitOps 관리자까지 쓰기를 막는 WORM 저장소는 아니다. 관리자용 최초 복사·문서 교체 Job만 같은 PVC를 쓰기 가능하게 마운트한다. Kubernetes 관리자 권한을 가진 사람은 이 보호 설정을 변경할 수 있다.

## 설치와 운영 명령

Windows PowerShell에서 실행한다. 전체 준비 순서는 `deploy` → `storage` → `platform` → `resume`이다. PG도 Ceph를 사용하므로 `storage`를 먼저 실행한다. 기존 PG의 이전 절차는 [PostgreSQL Ceph 가이드](postgres-ceph.md)를 따른다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
# 이미 설치된 VM 부팅
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab up
# Kubernetes·Ceph·platform이 준비된 뒤 이력서·모니터링 설치 및 전체 검증
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab resume
# 상태 확인 / 정상 종료
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab status
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab halt
```

`storage`와 `resume`은 빈 20 GiB 전용 디스크의 크기·VirtualBox serial·by-id 경로·서명을 확인하고 Rook에 전달한다. 재실행에서는 저장한 디스크 식별자와 기존 BlueStore 서명을 검사하며 포맷하지 않는다. 기존 HTML이 새 원본과 다르면 임의로 덮어쓰지 않고 실패한다. Rook·CSI 공식 Helm chart는 버전과 SHA256을 고정하고 렌더링한 manifest를 적용한다. Helm release로 관리하는 구성은 아니므로 `helm list`에 나타나지 않는다.

단계별로 namespace·비밀값 → Keycloak client/그룹 → Rook/CSI → CephCluster/Pool/StorageClass → PVC와 최초 파일 복사 → Argo CD Application → 검증 → PC 접속 정보 내보내기를 실행한다. Secret은 Bastion에서 생성하며 Git에 넣지 않는다.

검증만 하려면 `lab.ps1 ssh`로 Bastion에 들어가 다음을 실행한다.

```bash
/opt/interview/.venv/bin/python /opt/interview/resume/verify.py
~/.local/bin/kubectl -n resume get pods,pvc
~/.local/bin/kubectl -n argocd get application resume
~/.local/bin/kubectl -n rook-ceph get cephcluster,cephblockpool
~/.local/bin/kubectl get httproute -A
```

`halt`/`up`은 디스크를 보존한다. **`destroy`는 Ceph·PostgreSQL 디스크와 VM을 삭제한다.** 단일 Worker 1 또는 해당 디스크에 장애가 나면 Ceph 파일을 제공할 수 없다. 외부 백업과 HA는 구성하지 않았다.

## 실제 이력서로 교체

WSL 프로젝트의 `.local/resume-content/`에 `index.html`과 선택적인 `resume.pdf`를 둔다. 이 폴더는 `.gitignore`로 제외하며 디렉터리 권한은 0700, 파일 권한은 0600으로 관리한다. `lab.ps1`은 이 폴더의 HTML이 있으면 공개 샘플보다 우선하여 사용한다. 폴더가 없을 때는 `apps/resume/index.html`의 샘플을 사용한다. 실제 연락처·경력·PDF는 공개 GitHub에 커밋하지 않는다.

PDF는 최대 16 MiB이며 원본 바이트를 바꾸지 않는다. 웹페이지는 같은 출처의 `/resume.pdf`를 iframe으로 표시하고 새 창 보기·다운로드 링크를 제공한다. `/resume.pdf`도 동일한 OAuth2 Proxy 인증을 거치며, PDF에만 `X-Frame-Options: SAMEORIGIN`을 적용한다. 홈페이지의 외부 프레임 삽입은 계속 차단한다. PDF를 표시하는 UI와 인쇄·다운로드 기능은 브라우저의 PDF 뷰어를 사용한다.

현재 PC의 비공개 원본 위치는 `/home/yjkim/work/opensourceconsulting_interview/.local/resume-content`이다. 관리자가 수정한 내용을 반영하려면 Windows에서 명시적으로 실행한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab resume-publish
```

현재 파일을 Bastion의 `~/.local/share/interview-lab/web/resume/backup-<SHA256>.html` 또는 `.pdf`에 권한 0600으로 먼저 보관한다. PDF는 Kubernetes ConfigMap 크기 한계를 피하도록 짧게 실행되는 관리자 Job에 바이너리 스트림으로 전달하고 SHA256을 확인한다. PDF와 HTML은 각각 임시 파일에 쓴 뒤 atomic rename으로 교체한다. 두 파일 전체를 하나의 트랜잭션으로 교체하는 것은 아니다. 웹 컨테이너의 읽기 전용 설정은 유지된다. 게시 후 HTML·PDF HTTPS 응답의 SHA256, 익명 PDF 접근 차단, 쓰기·삭제 차단을 검증한다. 개인 PDF를 게시한 뒤 비공개 원본 폴더가 사라지면 자동으로 샘플로 되돌리지 않고 중단한다. 백업은 같은 실습 환경 안의 복사본이며 외부 재해 복구 백업이 아니다.

이력서 HTML의 Git 변경만으로 PVC 내용을 자동 교체하지 않는다. Argo CD가 자동 동기화하는 것은 `gitops/vagrant/resume`의 Deployment·Service·정책·Route 등이며 콘텐츠 교체는 위의 관리자 작업이다. 이 구분은 웹 애플리케이션에 쓰기 권한을 부여하지 않기 위한 것이다.

## 버전과 최소 Ceph 구성

| 구성요소 | 고정 버전 / 설정 |
|---|---|
| Rook operator | v1.21.3 |
| Ceph | v20.2.4 |
| CSI driver chart | 1.1.0 · RBD만 활성화 |
| OAuth2 Proxy | v7.15.6 |
| Nginx | 1.28.0-alpine |
| Ceph 배치 | MON 1, MGR 1, OSD 1 · Worker 1 |
| 이력서 저장소 | 20 GiB OSD에서 1 GiB PVC 할당 · replica 1 |

CephFS·RGW·Grafana·Alertmanager는 설치하지 않았다. Ceph 그래프용 Prometheus 단일 인스턴스를 추가했다.

Dashboard의 `PROMETHEUS_API_HOST`를 내부 Prometheus Service로 연결했다. 과거 빈 API 주소 때문에 발생한 `Invalid URL '/api/v1/query_range': No schema supplied` 오류는 이 연결로 해결한다. Prometheus는 15초마다 기존 Ceph 지표를 수집하며 Worker 2에 메모리 상한 384MiB와 별도 RBD PVC 1Gi로 배치한다. [설치·검증 및 보관 정책](monitoring.md)을 참고한다.

파일 하나를 제공하는 데는 RBD ext4 볼륨으로 충분하다. 파일이 작아도 Ceph와 CSI의 상시 실행 비용은 존재한다. 이 구성은 최소 실습용이며 Ceph 권장 운영용 HA 구성이 아니다.

현재 CephCluster는 `Ready`, PVC는 `Bound`이고 health는 `HEALTH_WARN`이다. 실제 경고를 숨기거나 비활성화하지 않았다.

| 경고 | 원인과 판단 |
|---|---|
| `POOL_NO_REDUNDANCY` | `.mgr`와 이력서 pool의 복제본이 1개라 장애 복구용 사본이 없음 |
| `AUTH_INSECURE_CLIENT_KEY_TYPE` | 현재 Linux 6.8 RBD 커널 클라이언트 호환을 위해 CSI 키에 기존 `aes` 사용 |
| `AUTH_INSECURE_KEYS_ALLOWED` | 기존 키 타입의 인증 허용 상태 |
| `AUTH_INSECURE_KEYS_CREATABLE` | 기존 키 타입의 생성 허용 상태 |

Rook은 커널 7.0 미만에서 CSI 키를 `aes`로 지정하도록 안내한다. 향후 지원 커널로 전환하고 키를 회전한 뒤 해당 인증 경고를 해소한다. 이 로컬 실습 설정을 그대로 인터넷 운영 환경에 적용하지 않는다. [Rook CephX 키 설정](https://rook.io/docs/rook/v1.21/Storage-Configuration/Advanced/cephx-key-rotation/), [Ceph 인증 설정](https://docs.ceph.com/en/tentacle/rados/configuration/auth-config-ref/)

## 검증 기록과 장애 대응

2026-12-05 실제 VM과 HTTPS 요청을 사용해 다음을 확인했다.

- 4개 VM 실행, Kubernetes 노드 3개 `Ready`.
- Windows에서 로컬 CA를 검증하며 이력서·Argo CD·Keycloak·Ceph Dashboard를 요청해 모두 HTTP 200 확인. 익명 이력서 응답은 로그인 화면이다.
- 익명 `/`·`/index.html` 접근 시 Keycloak 로그인 필요.
- `viewer` 로그인 성공, 반환 HTML이 Ceph에 기록한 SHA256과 일치.
- 인증된 열람자의 POST·PUT·DELETE 거부.
- Pod의 `service-resume` 사용, API 토큰 없음, 배포 수정·Pod 삭제·Secret 읽기 권한 없음.
- 컨테이너에서 파일 생성 시 `Read-only file system` 오류.
- 별도 검사 Pod가 내부 `resume-web:8080`·`resume-auth:4180`에 직접 접근하면 timeout. 검사 Job은 검증 후 삭제.
- `viewer`의 Argo CD Application 관리 API 접근 거부.
- Argo CD `resume` Application이 GitHub 커밋과 `Synced`·`Healthy`.
- Ceph Dashboard 관리자 API 로그인 성공.
- 사이트 로그아웃 후 같은 쿠키 세션으로 재접속할 때 Keycloak 로그인 화면 표시.
- 최종 `resume` 재실행 성공: 기존 Ceph 데이터와 PVC를 보존하고 전체 검증 및 PC 접속 정보 내보내기 완료.
- 동일 샘플 HTML로 관리자 게시 작업을 실행해 백업 생성·atomic 교체·후속 검증 성공.
- 이력서 Pod 재시작 후 동일 파일 SHA256과 로그인·읽기 전용 보호 유지.

| 증상 | 확인한 원인 / 조치 |
|---|---|
| Worker 1 부팅 시 SSH banner timeout | VirtualBox 로그·CLI 상태를 확인한 뒤 해당 VM만 reset하여 부팅 복구. 정확한 최초 지연 원인은 미확정 |
| CSI Pod 생성 실패, ServiceAccount 없음 | Rook operator chart와 CSI driver chart의 설치 범위를 혼동. 별도 공식 CSI driver chart의 Driver·ServiceAccount·RBAC를 함께 적용하여 해결 |
| Ceph health 경고 | 위 표의 replica 1 및 커널 인증키 호환 경고. 데이터 손상이나 PVC provision 실패로 해석하지 않음 |

검증은 CLI로 수행했다. 사용자 요청에 따라 Windows 앱과 브라우저를 조작하지 않았으며 시각적 렌더링과 제출용 스크린샷은 확인하지 않았다. 최초 설치 중 복구한 부분이 있으므로 새 VM 전체를 지우고 처음부터 설치한 재현 검증까지 했다는 의미는 아니다.

설정 근거: [Rook operator chart](https://rook.io/docs/rook/v1.21/Helm-Charts/operator-chart/), [CSI driver chart](https://rook.io/docs/rook/v1.21/Helm-Charts/csi-drivers-chart/), [Ceph Dashboard](https://rook.io/docs/rook/v1.21/Storage-Configuration/Monitoring/ceph-dashboard/), [OAuth2 Proxy Keycloak](https://oauth2-proxy.github.io/oauth2-proxy/configuration/providers/keycloak_oidc/), [OAuth2 Proxy 로그아웃](https://oauth2-proxy.github.io/oauth2-proxy/features/endpoints/).
