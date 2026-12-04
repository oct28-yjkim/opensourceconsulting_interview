# 로컬 Argo CD·Keycloak 웹 플랫폼

2026-12-05 기준 Vagrant Kubernetes에 설치한 구성이다. 현재 PC에서 host-only IP로 접속하며 인터넷에 공개한 주소는 아니다. Cilium Gateway가 HTTPS를 종료하고 경로별로 서비스를 연결한다. 이력서·Ceph까지 포함한 전체 구성과 검증은 [이력서 가이드](resume.md)에 기록한다.

```mermaid
flowchart LR
    PC["Windows 브라우저"] --> GW["Worker 1 · Cilium Gateway<br/>192.168.56.11:8443 · HTTPS"]
    GW -->|"/argocd"| ARGO["Worker 1 · Argo CD"]
    GW -->|"/auth"| KC["Worker 2 · Keycloak"]
    ARGO -. "OIDC · interview realm" .-> KC
    KC --> PG["Worker 2 · PostgreSQL<br/>전용 5 GiB 디스크 · local PV"]
```

## 접속과 계정

| 용도 | 주소 | 사용자 |
|---|---|---|
| Argo CD | https://192.168.56.11:8443/argocd/ | `LOG IN VIA KEYCLOAK` → `operator` |
| Argo CD 로컬 관리자 | 위와 동일 | `admin` |
| Keycloak 관리자 | https://192.168.56.11:8443/auth/admin/master/console/ | `lab-admin` |
| 샘플 이력서 | https://192.168.56.11:8443/ | `viewer` 또는 `operator` |
| Ceph Dashboard | https://192.168.56.11:8443/ceph-dashboard/ | Ceph 자체 계정 `admin` |

비밀번호는 설치 시 무작위로 생성하며 Git에 넣지 않는다. 현재 PC의 파일은 다음과 같다.

```text
C:\Users\se4of\AppData\Local\InterviewLab\vagrant\.generated\web-access.json
```

`argocd_local`, `keycloak_admin`, `argocd_keycloak_login`, `resume_viewer`, `ceph_admin` 항목에서 각각 확인한다. Windows 사용자 프로필의 접근 제한 폴더에 보관하며 관리자와 SYSTEM도 접근할 수 있다. 직접 PowerShell에서 확인할 때만 다음 명령을 실행한다. 결과에 비밀번호가 있으므로 공유하지 않는다.

```powershell
Get-Content "$env:LOCALAPPDATA\InterviewLab\vagrant\.generated\web-access.json"
```

`operator`는 `interview` realm의 `argocd-admins` 그룹에 속해 Argo CD 관리자 권한을 받는다. Keycloak의 `master` realm 관리자는 별도 `lab-admin` 계정이다. 임시 bootstrap 관리자는 초기 설정 후 삭제한다.

로그인 issuer·redirect URI는 `192.168.56.11:8443`으로 고정한다. `https://127.0.0.1:18443` 포워딩은 SSO 접속 주소로 사용하지 않는다.

## HTTPS 인증서

도메인이 없어 이 실습 전용 로컬 CA로 인증서를 발급했다. 브라우저 최초 접속 시 신뢰 경고가 나타날 수 있다. 이 로컬 IP의 실습 인증서임을 확인하고 진행하거나, 경고를 없애려면 공개 CA 인증서를 현재 Windows 사용자의 신뢰 저장소에 직접 등록한다. 설치 스크립트는 Windows 신뢰 설정을 자동 변경하지 않는다.

선택적으로 사용자가 실행할 명령:

```powershell
Import-Certificate -FilePath "$env:LOCALAPPDATA\InterviewLab\vagrant\.generated\web-ca.crt" -CertStoreLocation Cert:\CurrentUser\Root
```

CA 개인키는 Bastion에만 보관한다. 서버 인증서는 90일, CA는 365일 유효하며 자동 갱신은 아직 없다. 재실행 시 인증서가 1일 이내에 만료되거나 IP가 변경되면 중단하므로 별도 갱신이 필요하다. AWS 단계는 공개 주소와 인증서 발급·갱신을 다시 구성한다.

## 설치 및 재검증

이미 Kubernetes 설치와 `smoke`가 성공한 상태에서 Windows PowerShell로 실행한다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab platform
```

이 명령은 최신 payload를 Bastion에 올리고 네 VM의 NTP를 확인한다. 이어서 PostgreSQL 전용 디스크와 local PV, Keycloak, 최소 Argo CD, TLS Gateway·HTTPRoute, realm·OIDC client·계정을 구성한 뒤 HTTPS·로그인을 검증한다. VM 전체나 Kubernetes를 다시 설치하지 않는다. `deploy` 명령은 Kubernetes와 HTTP smoke까지만 실행한다.

원본 설정은 `vagrant/payload/platform/`에 있다. 비밀값 원본은 Bastion의 `/home/vagrant/.local/share/interview-lab/web/`에 권한 0700 디렉터리와 0600 파일로 보관한다. 재실행은 이 값을 사용하며 기존 계정 비밀번호를 자동 초기화하지 않는다. UI에서 비밀번호를 바꾸었다면 로컬 검증·접속 정보와의 일치도 직접 관리해야 한다. DB 데이터는 존재하지만 비밀값 원본을 잃어버린 경우 임의 재생성하지 않고 중단한다.

설치 없이 검증만 하려면 Bastion에서:

```bash
/opt/interview/.venv/bin/python /opt/interview/platform/verify.py
~/.local/bin/kubectl -n argocd get pods -o wide
~/.local/bin/kubectl -n keycloak get pods,pvc -o wide
~/.local/bin/kubectl -n platform-gateway get gateway
~/.local/bin/kubectl get httproute -A
```

기본 Bento VM에서 시간 동기화가 비활성 상태였고 Worker 2가 약 5분 느려 OIDC 토큰이 만료된 것으로 처리되었다. `time-sync.sh`가 Ubuntu `systemd-timesyncd`를 활성화하고 동기화 완료를 확인한다. DNS와 외부 UDP 123 통신이 필요하다. [Ubuntu 시간 동기화 문서](https://ubuntu.com/server/docs/how-to/networking/timedatectl-and-timesyncd/)

## 설치 범위와 데이터

| 구성요소 | 버전·배치 | 비고 |
|---|---|---|
| Argo CD | 3.6.4 · Worker 1 | server, repo-server, application-controller, Redis 각 1개 |
| Keycloak | 26.8.2 · Worker 2 | production `start`, 단일 인스턴스·로컬 캐시 |
| PostgreSQL | 17.12-bookworm · Worker 2 | 전용 ext4 디스크, 4 GiB local PV/PVC |
| HTTPS 진입점 | 기존 Cilium Gateway · Worker 1 | 8443, 경로 `/argocd`·`/auth` |

Argo CD는 직접 OIDC를 사용해 Dex가 필요하지 않다. 메모리 절약을 위해 ApplicationSet·Notifications 컨트롤러도 설치하지 않는다. 사용자 저장소 `https://github.com/oct28-yjkim/opensourceconsulting_interview.git`의 `codex/vagrant-lab` 브랜치에서 `gitops/vagrant/resume`을 `resume` Application으로 동기화한다. Rook-Ceph와 이력서는 별도의 `resume` 명령으로 설치하며 현재 배포를 완료했다.

Keycloak의 사용자·realm·client 데이터는 PostgreSQL에 저장한다. PostgreSQL은 외부에 노출하지 않으며 같은 namespace의 Keycloak Pod만 네트워크 정책으로 접근한다. Keycloak HTTP는 Cilium ingress 경로로 제한하고 관리용 health 포트는 Gateway로 공개하지 않는다. Argo CD의 익명 접근은 비활성화한다.

Worker 2의 추가 디스크를 크기·VirtualBox 고유 식별자·파일시스템 서명으로 확인하고 `/var/lib/interview-postgres`에 UUID로 마운트한다. 기존의 다른 파일시스템은 덮어쓰지 않는다. `platform` 명령은 Worker 1의 Ceph 디스크와 OS 디스크를 변경하지 않는다. Ceph 디스크는 `resume` 명령에서 별도로 검사하고 Rook이 관리한다.

PV의 `Retain`은 PVC 삭제 후 Kubernetes가 데이터를 지우지 않는 정책이다. **`vagrant destroy`는 VM과 연결된 Vagrant 데이터 디스크를 삭제하므로 DB도 사라진다.** 평소 중단은 `lab.ps1 halt`, 재시작은 `lab.ps1 up`을 사용한다. 단일 DB·Keycloak·진입점이므로 재시작 중 잠시 로그인이 실패할 수 있다. HA와 외부 백업은 아직 구성하지 않았다.

## 검증 기록

2026-12-04 실제 클러스터에서 확인했다.

- Windows에서 로컬 CA 검증을 적용한 두 HTTPS 페이지 응답 200. 로컬 CA에 폐기 목록이 없어 Windows curl에는 `--ssl-revoke-best-effort`를 함께 사용했다.
- Argo CD 로컬 관리자 로그인, Keycloak 영구 관리자 API 로그인과 `interview` realm 조회 성공.
- Argo CD → Keycloak 로그인 폼 → `operator` 인증 → OIDC callback → Argo CD 인증 API 접근 성공.
- 익명 사용자의 Argo CD applications API 접근 차단 확인.
- PostgreSQL과 Keycloak Pod를 각각 재시작한 후 기존 계정과 SSO 유지 확인. 재시작 직후에는 DB 연결·Gateway 경로가 복구되는 동안 일시적인 오류가 있었다.
- Argo CD의 GitHub 저장소 연결 `Successful`, 두 HTTPRoute의 `Accepted=True`·`ResolvedRefs=True` 확인.
- 플랫폼 재적용 시 기존 디스크 UUID와 데이터를 보존하고 SSO 재검증 성공. Kubernetes가 만드는 해당 PostgreSQL PV의 정상 bind mount도 디스크 검사에서 확인한다.
- 네 VM 모두 NTP 동기화 완료.

검증은 CLI의 HTTPS 요청·쿠키·리다이렉트 흐름으로 수행했다. 사용 중인 Windows 브라우저를 조작하지 않았으며, 화면 렌더링 자체는 별도 육안 확인이 필요하다.

설정 근거: [Argo CD ingress 경로 설정](https://argo-cd.readthedocs.io/en/stable/operator-manual/ingress/), [Argo CD OIDC](https://argo-cd.readthedocs.io/en/stable/operator-manual/user-management/), [Keycloak reverse proxy](https://www.keycloak.org/server/reverseproxy), [Keycloak PostgreSQL 지원](https://www.keycloak.org/server/db).
