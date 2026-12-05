# 이력서·Ceph·접근 권한

`service-resume`은 이력서 웹 Pod가 사용하는 **Kubernetes ServiceAccount 이름**이다. 사람이 로그인하는 Keycloak 계정이나 애플리케이션 이름과 구분한다. 배포 이름은 `resume-web`, Argo CD Application 이름은 `resume`이다.

[전체 설치 순서](vagrant.md), [웹 주소·계정·구성도](platform.md#접속과-계정)를 참고한다.

## 인증·GitOps·파일 제공

1. 브라우저가 Cilium Gateway를 통해 OAuth2 Proxy에 접근한다.
2. Keycloak OIDC + PKCE 로그인 후 `resume-viewers` 그룹을 확인한다.
3. 프록시가 내부 Nginx에 요청하고 Nginx는 Ceph PVC의 HTML·PDF를 제공한다.
4. 로그아웃은 웹 쿠키와 해당 Keycloak SSO 세션을 종료한다.

Argo CD는 `codex/vagrant-lab` 브랜치의 `gitops/vagrant/resume`을 자동 동기화한다. Deployment·Service·정책·HTTPRoute 등을 관리하고 PVC의 자동 prune은 방지한다. 파일 내용은 관리자 게시 절차로 교체한다.

## 수정·삭제 방지 범위

- Nginx는 비루트 UID 101, 읽기 전용 루트와 PVC 마운트를 사용한다. 파일 권한은 0444다.
- `service-resume`에는 RoleBinding을 주지 않으며 API 토큰 자동 마운트를 끈다.
- POST·PUT·DELETE 요청을 거부하고 업로드·편집 API를 제공하지 않는다.
- Nginx의 접근은 같은 namespace의 OAuth2 Proxy로, 프록시의 진입은 Cilium ingress로 제한한다.
- 일반 열람자 `viewer`에게 Argo CD 관리 권한을 주지 않는다.

이 보호는 일반 열람자와 웹 컨테이너를 대상으로 한다. 클러스터·VM·GitOps 관리자의 변경 권한까지 막는 WORM 저장소는 아니다. 최초 적재·문서 교체 Job만 관리자 작업으로 PVC를 쓰기 가능하게 연결한다.

## 콘텐츠 교체

공개 Git에는 `apps/resume/index.html`의 샘플만 보관한다. 실제 콘텐츠는 원본 체크아웃의 `.local/resume-content/index.html`, `.local/resume-content/resume.pdf`에 두며 Git에서 제외한다. `stage`는 비공개 HTML이 있으면 해당 폴더를 선택한다.

PDF도 같은 로그인 경로를 거친다. 인증된 응답의 원본 해시·Range 요청을 검증하고, PDF에는 `X-Frame-Options: SAMEORIGIN`을 사용해 같은 사이트의 PDF 표시를 허용한다. 첫 페이지 HTML의 외부 프레임 차단은 유지한다.

Windows에서 [공통 `$lab` 경로](vagrant.md#공통-명령)를 정의한 뒤 실행한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab resume-publish
```

게시 전 기존 HTML·PDF를 Bastion의 `~/.local/share/interview-lab/web/resume/backup-<SHA256>.*`에 보관한다. 새 파일은 임시 파일에 기록한 뒤 atomic rename으로 교체한다. HTML과 PDF 전체를 하나의 트랜잭션으로 교체하는 것은 아니다. 게시 후 내용 해시·로그인·쓰기 거부를 검증한다.

기존 콘텐츠와 새 원본이 다르면 일반 `resume` 설치는 덮어쓰지 않는다. 실제 PDF를 게시한 뒤 비공개 원본 폴더가 사라졌으면 자동으로 샘플로 되돌리지 않고 중단한다. 백업은 같은 실습 환경 안의 복사본이며 별도 장비의 정기 백업은 아니다.

## Ceph 구성과 경고

| 항목 | 설정 |
|---|---|
| Rook / Ceph | 1.21.3 / 20.2.4 |
| CSI driver chart | 1.1.0, RBD 사용 |
| 저장 장치 | Worker 1의 전용 raw VDI 20GiB |
| 배치 | MON 1, MGR 1, OSD 1 · 복제본 1 |
| Pool / SC | `resume-pool` / `rook-resume-rbd`, ext4, Retain |
| 활성 PVC | 이력서 1Gi, PostgreSQL 4Gi, Prometheus 1Gi |
| 기타 | CephFS·RGW·Prometheus Operator 미설치 |

디스크는 크기·VirtualBox serial·by-id·서명을 확인하고 사용한다. 재실행에서는 기존 디스크 식별자와 Ceph 서명을 확인하며 포맷하지 않는다. Rook·CSI chart는 버전과 SHA256을 고정해 렌더링된 manifest를 적용하므로 Helm release 목록과는 다르다.

현재 실습의 `HEALTH_WARN`은 다음 사유다. 검증기는 이 목록을 출력하며, 다른 경고나 `HEALTH_ERR`를 성공으로 처리하지 않는다.

| 경고 | 의미 |
|---|---|
| `POOL_NO_REDUNDANCY` | `.mgr`·`resume-pool`의 복제본 1, 장애 시 중복 사본 없음 |
| `AUTH_INSECURE_CLIENT_KEY_TYPE` | 현재 커널 RBD 클라이언트 호환을 위해 CSI의 기존 `aes` 키 사용 |
| `AUTH_INSECURE_KEYS_ALLOWED` | 기존 키 타입의 인증 허용 |
| `AUTH_INSECURE_KEYS_CREATABLE` | 기존 키 타입의 생성 허용 |

이 최소 구성은 HA를 제공하지 않는다. 커널·키 타입의 지원 조건은 [Rook CephX 문서](https://rook.io/docs/rook/v1.21/Storage-Configuration/Advanced/cephx-key-rotation/)를 참고하며, 운영 전 별도 보완 대상이다.

## 검증

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage storage
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage resume -Deep
```

기능 검증은 익명 접근 차단, viewer 로그인, HTML/PDF 원본 해시, 로그아웃, API 권한과 파일 쓰기 거부, 내부 Service 우회 차단, Argo CD 상태, Ceph Dashboard 로그인을 확인한다. 네트워크 검사용 임시 Job은 삭제한다. Prometheus 그래프는 [모니터링 단계](monitoring.md)에서 별도로 검증한다.

실제 확인 결과는 [제출 검증 결과](verification.md), 초기 장애는 [구축 기록](history/2026-12-bootstrap.md)에 남겼다.
