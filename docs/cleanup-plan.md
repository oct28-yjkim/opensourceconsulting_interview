# 문서·스크립트 정리 및 단계별 실행 계획

작성일: 2026-12-05 · 기준 커밋: `d99f347` · 대상: 1차 Vagrant 환경

목표는 처음 설치하는 사람과 이미 설치된 환경을 확인하는 사람이 각각 한 가지 절차를 따라가도록 만드는 것이다. 이번 점검에서는 저장소와 실제 클러스터를 확인하고 아래 정리 계획을 작성했다. 스크립트 삭제·이동과 명령 추가는 후속 구현 항목이다.

## 1. 기준 환경과 보존 범위

실행용 원본은 WSL의 `/home/yjkim/work/opensourceconsulting_interview`다. Windows의 `C:\Users\se4of\Documents\ChatGPT\Interview`에는 저장소에 없는 초기 AWS 초안과 스크립트도 있으므로 두 폴더를 통째로 동기화하지 않는다.

| 구분 | 확인한 현재 상태 |
|---|---|
| 클러스터 | `cp1`, `worker1`, `worker2` 모두 Ready |
| 주요 서비스 | PG·Keycloak·Argo CD·이력서·Prometheus의 Deployment/StatefulSet 모두 준비 완료 |
| GitOps | `resume` Application Synced / Healthy, `d99f347` |
| 활성 저장소 | PG 4Gi, 이력서 1Gi, Prometheus 1Gi 모두 `rook-resume-rbd` |
| 이전 저장소 | `postgres-data` local PVC 4Gi가 복구용으로 남아 있음 |
| Ceph | Ready / HEALTH_WARN. 단일 복제 및 기존 인증키 관련 경고 4종 |
| 웹 진입점 | `https://192.168.56.11:8443`, 현재 PC의 host-only 접근 |

이번 상태 점검은 Kubernetes API 조회 기준이다. 로그인·파일 해시·Pod 재시작 검증은 [직전 PG 이전 기록](postgres-ceph.md)에 있으며, 이번 계획 작성 중 다시 재시작하지 않았다.

보존할 대상은 현재 VM·VDI, 기존 local PVC/PV, Bastion의 SQL 백업·인증정보, `.generated`, `.vagrant`, `.local/resume-content`다. `docs/architecture.md`의 기존 미커밋 변경도 유지한다. SQL 백업의 PC 복사는 이 정리 작업에 포함하지 않는다.

## 2. 발견한 정리 대상

| 우선순위 | 파일·위치 | 확인한 문제 | 정리 방향 |
|---|---|---|---|
| 1 | [vagrant.md](vagrant.md), [platform.md](platform.md), [resume.md](resume.md) | 설치 순서·접속·현재 구성·과거 실행 기록이 반복됨 | 전체 설치 순서는 `vagrant.md` 한 곳에서 관리하고 나머지는 담당 기능 설명과 링크로 축약 |
| 1 | `vagrant/lab.ps1`의 `check` | 도구가 없어도 안내만 출력하며 포트·자원·구성 충돌을 판정하지 않음 | 필수 조건 실패 시 종료 코드 1, 여유 공간·메모리 등은 근거와 함께 경고/실패 구분 |
| 1 | `vagrant/lab.ps1` | `status`는 VM 상태뿐이며 통합 검증 명령이 없음 | 설치 없이 실행하는 단계별 `verify` 진입점 추가 |
| 1 | `resume/install.py::main()` | `storage` 뒤 `resume`을 실행하면 Rook·Ceph를 다시 적용하고 Prometheus 설치도 함께 수행 | Ceph·플랫폼·이력서·모니터링의 설치 단계를 분리하고 선행 조건을 검사 |
| 1 | `resume/verify.py` | Prometheus 주소가 비어 있으면 INFO만 출력하고 전체 검증이 통과할 수 있음 | 이력서 검증과 전체 검증을 분리. 전체 검증에서는 모니터링 누락을 실패 처리 |
| 1 | `lab.ps1`의 `Stage-Lab`, `scripts/bastion.sh` | 복사 위주라 원본에서 없앤 스크립트가 runtime·Bastion에 남을 수 있음 | 소스 정리 시 폐기한 관리 파일의 정확한 경로만 함께 정리. 상태·비밀 파일에 광범위한 삭제 동기화를 적용하지 않음 |
| 2 | `platform/prepare-storage.py` | 저장소의 호출부가 사라진 과거 local PG 디스크 준비 코드 | 호출 없음과 기존 마운트 유지 확인 후 일반 payload에서 제거. 이전 코드는 Git 이력으로 조회 |
| 2 | `platform/migrate-postgres-ceph.py`, [postgres-ceph.md](postgres-ceph.md) | 완료된 일회성 이전 작업이 새 설치 명령과 나란히 표시됨 | 기본 설치 순서에서 제외하고 `pg-ceph`를 유지보수·이전 항목에 표시. 복구·재검증 기능은 보존 |
| 2 | `vagrant/lab.json`, `vagrant/tests/test_config.py` | Worker 2의 5Gi 디스크가 새 설치에도 필수로 정의됨 | 현재 복구용 디스크는 유지. 신규 환경에서 제외할 수 있는 별도 설정과 호환 검증을 후순위로 검토 |
| 2 | `lab.ps1`의 `deploy`, `stage`, `validate` 설명 | `deploy`는 전체 서비스 설치가 아니며 `validate`도 staging·키 생성을 포함함 | 실제 작업 범위를 명시. 수동 단계 실행에서는 중복 `stage`를 필수 단계에서 제외 |
| 2 | [platform.md](platform.md), [vagrant.md](vagrant.md) | 실제 이력서 배포 후에도 일부 표제가 “샘플 이력서”로 남음 | 현재 서비스와 공개 저장소의 샘플 콘텐츠를 구분해 표현 수정 |
| 2 | 각 문서의 최초 장애·재시도 기록 | `--skip-tags` 같은 당시 복구 명령이 정상 설치 문서에 포함됨 | 면접용 장애 기록으로 보존하되 `docs/history/2026-12-bootstrap.md`로 모아 정상 절차와 구분 |
| 3 | `lab.ps1`의 과거 HAProxy 파일 정리 | 오래된 호환 코드지만 기존 staging 파일 제거 용도가 있음 | 단순 삭제하지 않고 현재 runtime·Bastion 잔존 파일 확인 후 폐기 정책에 통합 |
| 3 | Windows에만 있는 `DEPLOYMENT_PLAN.md`, `scripts/`, `infra/` 등 | 초기 AWS 계획이며 현재 WSL Git 추적 대상과 다름 | 이번 Vagrant 정리 커밋에 섞지 않음. AWS 2차 시작 때 별도 검토 |

공개 샘플 HTML, 디스크 식별·서명 검사, 비밀값 재생성 방지, 인증·권한 검증은 유지한다. `smoke`도 Cilium의 노드 간 경로를 검증하므로 유지하고 임시 테스트 리소스의 유지/정리 시점을 명시한다.

## 3. 문서별 역할

| 문서 | 최종 역할 |
|---|---|
| `README.md` | 현재 구성 요약, 새 설치/기존 환경 확인의 진입 링크, 필수 경로 |
| `docs/vagrant.md` | PC 준비부터 설치·확인·정상 종료까지의 단일 실행 절차 |
| `docs/platform.md` | Argo CD·Keycloak·PG·TLS의 구조, 계정과 접근, 운영 주의점 |
| `docs/resume.md` | `service-resume`, 로그인·GitOps·읽기 전용 파일·콘텐츠 교체의 역할과 절차 |
| `docs/monitoring.md` | Prometheus 수집·보관 정책, Ceph 그래프 확인과 장애 진단 |
| `docs/postgres-ceph.md` | 완료된 PG 이전 증거, 백업 위치, 기존 환경의 수동 이전 참고 |
| `docs/history/2026-12-bootstrap.md` | 당시 장애·원인·조치·재검증을 보존할 기록 문서 (추가 예정) |
| `docs/architecture.md` | 2차 AWS 설계. 로컬의 실제 설치 결과와 구분 |

접속 URL·실행 경로·설치 순서는 주 문서 한 곳에 두고 다른 문서는 링크로 연결한다. 과거 비용·버전 조사 결과를 현재 검증 결과처럼 옮기지 않는다. 이 계획 문서는 구현 후 체크리스트를 완료 처리하고 운영 문서 진입점에서는 제외한다.

## 4. 현재 스크립트로 실행 가능한 설치 순서

아래는 현재 존재하는 명령이다. 이미 설치된 환경에서는 5절의 확인 절차를 사용한다. 새 설치는 각 단계의 완료 조건을 확인한 다음 단계로 진행한다.

Windows PowerShell에서 실행 경로를 한 번 정의한다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
function Invoke-Lab {
    param([Parameter(Mandatory=$true)][string]$Action)
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab $Action
    if ($LASTEXITCODE -ne 0) { throw "Lab 단계 실패: $Action" }
}
```

| 단계 | 실행 명령 | 확인 방법·완료 조건 | 실패 시 확인 / 재실행 범위 |
|---|---|---|---|
| 0. PC 준비 | `Invoke-Lab check` | Windows Vagrant·VirtualBox 경로와 버전, WSL 원본 경로 확인. 현재 `check` 출력 자체는 준비 완료 판정이 아님 | 도구·WSL 경로와 디스크/메모리 여유 확인 후 다시 점검 |
| 1. 구성 검증 | `Invoke-Lab validate` | Vagrant 구성 검증 성공, 종료 코드 0. staging과 SSH 키 준비도 수행 | 설정 오류 수정 후 같은 명령. 별도 `stage`는 필수 아님 |
| 2. VM 준비 | `Invoke-Lab up` | `Invoke-Lab status`에서 VM 4대 running, `Invoke-Lab ssh`로 Bastion 접속 | VM·SSH·호스트 전용 네트워크·NTP 확인. 생성되지 않은 VM부터 복구 |
| 3. Kubernetes | `Invoke-Lab cluster` | Bastion에서 `kubectl get nodes`: 3대 Ready, Cilium·CoreDNS 정상 | Kubespray 로그의 실패 작업을 확인. 과거 `--skip-tags`를 그대로 복사하지 않음 |
| 4. Cilium 경로 | `Invoke-Lab smoke` | 내부 HTTP와 Windows `127.0.0.1:18080` 응답에 `interview-lab gateway works` | Gateway·HTTPRoute·Service·Worker 2 Pod 확인 후 smoke만 재실행 |
| 5. Ceph | `Invoke-Lab storage` | CephCluster·pool Ready, SC `rook-resume-rbd`, OSD 1개와 CSI 준비 | 디스크 식별·Ceph 이벤트·CSI 확인. 디스크 초기화로 해결하지 않음 |
| 6. 플랫폼 | `Invoke-Lab platform` | PG `postgres-data-ceph` 4Gi Bound, PG·Keycloak·Argo CD 준비 완료, HTTPS·OIDC 검증 PASS | 선행 Ceph, PVC 이벤트, 시간·인증서·로그인 경로 확인. 기존 local PG는 일반 설치 대신 이전 절차 사용 |
| 7. 이력서·모니터링 | `Invoke-Lab resume` | 현재 구현은 Ceph 재적용·Prometheus 설치까지 포함. 이력서·PDF·권한·Argo CD·Ceph 그래프 검증 PASS | 출력된 실패 단계에서 확인. 콘텐츠 교체는 `resume-publish`로 명시적으로 수행 |
| 8. 최종 확인 | 5절의 확인 명령 | 원하는 계정으로 접속, 활성 PVC 3개 확인, Argo CD Synced/Healthy, Prometheus 지표 정상 | 실패한 구성요소만 조사·수정하고 해당 검증을 재실행 |

`deploy`는 현재 1~4단계를 묶은 명령이다. 전체 서비스 설치와 같은 의미로 안내하지 않는다. `monitoring`은 현재도 Prometheus만 따로 적용하는 명령이며, 위 순서의 `resume` 뒤에 추가로 실행할 필요는 없다.

## 5. 이미 설치된 환경의 확인 절차

Windows에서 꺼진 VM은 `Invoke-Lab up`으로 켜고 `Invoke-Lab status`로 상태를 확인한다. 이미 실행 중이면 부팅 단계는 건너뛴다. `Invoke-Lab ssh`로 Bastion에 접속한 뒤 아래 명령을 단계별로 실행한다.

```bash
export PATH="$HOME/.local/bin:$PATH"

# Kubernetes·네트워크 조회
kubectl get nodes -o wide
kubectl -n kube-system get pods -o wide

# Ceph와 실제 사용하는 PVC 조회
kubectl -n rook-ceph get cephcluster,cephblockpool
kubectl get storageclass rook-resume-rbd
kubectl -n keycloak get pods,pvc
kubectl -n resume get pods,pvc
kubectl -n rook-ceph get pvc

# GitOps와 외부 요청 경로 조회
kubectl -n argocd get application resume
kubectl get gateway,httproute -A

# Ceph 연결·관리자·Argo CD SSO 기능 검증
/opt/interview/.venv/bin/python /opt/interview/platform/verify.py

# 이력서·PDF·권한·Ceph Dashboard 통합 검증
/opt/interview/.venv/bin/python /opt/interview/resume/verify.py

# 모니터링을 명시적으로 단독 검증
/opt/interview/.venv/bin/python /opt/interview/resume/monitoring.py --verify-only
```

위 Python 검증은 로그인 세션을 생성한다. 이력서 검증에는 쓰기 거부 확인 요청과 임시 NetworkPolicy 검사 Job의 생성·삭제도 포함된다. 서비스 재설치나 PG 재시작은 수행하지 않는다. 단순 상태 조회만 필요하면 `kubectl get` 구간까지 실행한다.

현재 정상 기준은 활성 PVC 3개 Bound, 필요한 Pod Ready, Argo CD Synced/Healthy, Gateway Programmed 및 HTTPRoute Accepted/ResolvedRefs, 검증 스크립트의 종료 코드 0이다. Ceph의 기존 경고는 사유와 함께 표시하고 새로운 경고나 `HEALTH_ERR`는 별도로 조사한다. Prometheus 수집 대상 3개 UP, 그래프 8개와 용량 기준 2개의 최근 데이터 응답도 확인한다.

운영을 마치면 Bastion에서 `exit` 후 Windows에서 `Invoke-Lab halt`로 정상 종료한다. `destroy`는 정리 계획 실행이나 일상 종료에 사용하지 않는다.

## 6. 스크립트 정리 후 목표 절차

아래 명령 형태는 **추가할 인터페이스이며 현재 실행할 수 없다**.

```powershell
# 제안: 상태 조회 중심, 리소스 적용·재시작·검사 Job 생성 없음
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all

# 제안: 로그인·PDF·권한·임시 Job을 포함하는 기능 검증
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all -Deep
```

`-Stage`는 `cluster`, `storage`, `platform`, `resume`, `monitoring`, `all`을 지원하도록 한다. `verify`는 provisioning·pip 설치·Secret 재적용을 호출하지 않는다. 전체 검증에서 모니터링이나 다른 필수 요소가 누락되면 실패해야 한다. PG·Prometheus Pod 재시작 검증은 별도의 수동 유지보수 절차로 둔다.

책임 분리 후 새 설치 순서는 `check → validate → up → cluster → smoke → storage → platform → resume → monitoring → verify all -Deep`로 한다. `resume`의 단계 검증은 이력서 범위만 검사하고, `monitoring` 이후의 전체 검증에서 모든 구성요소를 확인한다. 이렇게 해야 Prometheus를 나중에 설치하는 순서와 검증 조건이 충돌하지 않는다.

설정 원본은 기존 `lab.json`, `kubespray/group_vars`, 각 컴포넌트 manifest를 유지한다. 정리를 이유로 버전·checksum·이미지·Pod 배치·스토리지 설정을 동시에 바꾸지 않는다.

## 7. 구현 순서와 완료 조건

| 순서 | 작업 단위 | 완료 조건 |
|---|---|---|
| 1 | 문서 구조와 표현 정리 | 새 설치/기존 확인/유지보수 진입점 구분, 샘플·실제 서비스 표제 수정, 과거 복구 기록 이동, 깨진 상대 링크 없음 |
| 2 | `check` 보강, `help`·단계별 `verify` 추가 | 누락된 필수 조건·필수 서비스는 nonzero 종료, 검증 모드는 설치 함수를 호출하지 않음, 실패한 단계와 진단 명령 출력 |
| 3 | 설치 역할 분리 | `storage`는 Ceph, `platform`은 PG·인증·Argo CD·TLS, `resume`은 앱·콘텐츠·GitOps, `monitoring`은 Prometheus만 담당. 각 단계에 선행 조건 검사 |
| 4 | 미사용 코드와 staging 잔재 정리 | `prepare-storage.py` 호출 0건 확인 후 제거, 원본·Windows runtime·Bastion의 폐기 파일 일치. 기존 데이터 디스크·개인 파일·백업 보존 |
| 5 | 재현성·회귀 검증 후 문서 확정 | 기존 환경 검증 통과, 실행 예제와 실제 옵션 일치, 변경 파일과 검사 결과 기록 |

각 단위는 별도 커밋으로 남겨 문제가 생기면 코드·문서를 되돌릴 수 있게 한다. 이미 완료된 PG 이전을 되풀이하거나 현재 VM을 삭제해 검증하지 않는다.

검증은 다음 범위로 수행한다.

- 문서 링크·PowerShell/Python/Bash/YAML 구문과 필요한 기존 설정 검사.
- 잘못된 선행 조건에서 설치를 시작하지 않는지, 미구현/없는 서비스가 성공으로 표시되지 않는지 확인.
- 기존 환경에서 변경 전후 PVC UID·SC·PG 데이터·이력서 해시가 유지되는지 확인. 실제 값과 비밀 내용은 공개 로그에 노출하지 않는다.
- 통합 검증의 로그인·파일·권한·모니터링 확인. 검사 Job은 완료 후 정리한다.
- 완전한 새 설치는 기존 환경과 분리된 빈 실습 환경에서 별도로 검증한다. 기존 클러스터 재검증만으로 “새 VM에서 처음부터 성공”이라고 기록하지 않는다.

## 8. 계획 진행 상태

- [x] 실제 Git 추적 파일과 Windows 초안의 차이 확인
- [x] 현재 클러스터·PVC·GitOps 상태 조회
- [x] 삭제 후보·보존 대상·문서 역할·실행 순서 정의
- [ ] 문서 구조 정리 구현
- [ ] 단계별 확인 명령 구현
- [ ] 설치 책임 분리 및 미사용 코드 정리
- [ ] 기존 환경 회귀 검증
- [ ] 별도 빈 환경의 신규 설치 검증
