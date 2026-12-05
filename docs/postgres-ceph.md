# PostgreSQL Ceph RBD 이전

2026-12-05 Keycloak의 PostgreSQL을 Worker 2 local PV에서 Ceph RBD로 이전했다. PG Pod 이름과 Service 주소·계정은 유지하고 데이터 PVC만 변경했다.

| 항목 | 이전 | 현재 |
|---|---|---|
| Namespace / Pod | `keycloak` / `postgres-0` | 동일 |
| PVC | `postgres-data` | `postgres-data-ceph` |
| StorageClass | `interview-local` | `rook-resume-rbd` |
| PVC 용량 | 4Gi | 4Gi |
| 저장 위치 | Worker 2의 5Gi ext4 디스크 | Worker 1의 Ceph `resume-pool`, 별도 RBD 이미지 |
| 데이터 보존 | 기존 PVC·PV·디스크 유지 | PV reclaim policy `Retain` |

이력서·Prometheus·PG는 같은 SC와 pool을 쓰지만 각각 독립된 PVC와 파일시스템을 사용한다. 4Gi는 PG 볼륨의 논리 용량이며 Ceph OSD 디스크 4Gi를 즉시 전부 사용하는 뜻은 아니다. Ceph는 단일 OSD·복제본 1이므로 저장소 장애 시 PG와 Keycloak 로그인도 중단된다. 이 변경은 DB HA를 추가하지 않는다.

## 설치와 이전

새 환경 설치 순서는 `deploy` → `storage` → `platform` → `resume`이다. `storage`가 Rook·CSI·Ceph·SC를 먼저 준비하고 `platform`이 Ceph PVC로 새 PG를 초기화한다. 기존 local PG가 있는 상태에서 `platform`을 실행하면 자동 전환하지 않고 중단한다.

기존 환경의 이전은 Windows PowerShell에서 실행한다. Keycloak을 잠시 중지하므로 이력서·Argo CD의 새 SSO 로그인에 일시적인 영향이 있다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab pg-ceph
```

이전 스크립트는 다음 순서로 진행한다.

1. 원본 local PVC, Ceph 상태·가용 공간, PostgreSQL 17 및 외부 tablespace 부재 확인.
2. 새 Ceph PVC가 `Bound`인지 확인하고 Keycloak 중지.
3. 역할까지 포함한 `pg_dumpall` 전체 SQL 백업과 Keycloak 테이블별 행 수·내용 해시 저장.
4. PG를 정상 종료하고 `pg_controldata`의 `shut down` 상태 확인.
5. Worker 2의 임시 Job에서 원본을 읽기 전용으로 연결하고 전체 PGDATA를 Ceph로 복사. 파일별 SHA256·소유권·권한 비교.
6. 복사 Job 삭제 후 StatefulSet의 PVC를 교체하고 PG 시작. 테이블별 내용 해시를 이전 값과 비교.
7. Keycloak 시작, 관리자·Argo CD OIDC 로그인을 검증.

복사 대상에 기존 데이터가 있으면 덮어쓰지 않고 동일성만 확인한다. 이미 PG가 Ceph PVC를 사용하면 재복사 없이 연결·로그인을 검증한다. 정상 종료 후 전체 데이터 디렉터리를 복사하는 이유는 [PostgreSQL 파일 시스템 백업 조건](https://www.postgresql.org/docs/17/backup-file.html)에 따른다.

## 백업과 복구 범위

Bastion의 비공개 폴더에 이전 시각별로 저장한다. 폴더는 0700, 파일은 0600이며 Git에는 넣지 않는다.

```text
/home/vagrant/.local/share/interview-lab/web/postgres-ceph-migration/<UTC 시각>/
  postgres-all.sql.gz       전체 SQL 백업 (계정 정보 포함)
  original-statefulset.json 이전 StatefulSet
  report.json              진행 단계·백업 해시·DB 비교 결과
  copy-verification.log    파일 복사 검증 결과
```

Keycloak을 다시 시작하기 전 실패하면 스크립트가 기존 local PVC로 되돌린다. Keycloak 재개 후에는 새 쓰기가 발생할 수 있어 자동으로 되돌리지 않는다. 이 단계에서 문제가 생기면 Ceph의 최신 DB를 먼저 백업하고 원인을 확인한다. 이전 local 디스크는 이전 시점 복사본이며 이후 변경 사항을 포함하지 않는다.

`Retain`은 외부 백업이나 HA가 아니다. `vagrant destroy`는 VM 디스크를 삭제하므로 사용 전 별도 백업이 필요하다. 평소에는 `halt`로 정상 종료한다. SQL 백업은 비밀번호 등 민감한 내용을 포함하므로 저장소에 커밋하거나 로그로 출력하지 않는다.

이번 성공한 이전의 백업 폴더는 `20261205T021808Z`다. 백업은 Bastion 안에만 보관되어 있고 Windows PC로 복사하지 않았다. 정기 백업이나 별도 장비의 백업은 구성하지 않았다.

## 실제 이전 검증

- 정상 종료 상태에서 PGDATA 파일 1,774개의 SHA256이 일치했다.
- Keycloak public schema의 101개 테이블, 1,667개 행의 내용 해시가 이전 전후 일치했다.
- 사용자 3명, realm 2개, client 15개가 유지됐다.
- PG가 Worker 2에서 Ceph CSI로 연결된 `/dev/rbd2`를 사용하며 PGDATA 실제 크기는 약 69MiB다. 장치 번호는 재부착 시 바뀔 수 있다.
- 기존 local PVC·PV와 5Gi 디스크를 보존했다. SQL 백업의 SHA256·gzip 무결성·완료 표시·0600 권한을 확인했다.
- `platform` 설정 재적용 후에도 새 PVC를 유지하며 관리자·Argo CD OIDC 로그인이 성공했다.
- PG Pod를 재생성한 뒤에도 기존 계정·realm·Argo CD SSO·이력서 로그인이 유지됐다. 실제 PDF 원본 해시와 읽기 전용·권한 제한도 통과했다.
- Ceph Dashboard 로그인, Prometheus 3개 수집 대상, 사용량 그래프 8개와 용량 기준 2개의 현재 데이터 응답을 확인했다.

복사 검증 과정에서 CSI의 `fsGroup`에 의해 상속된 setgid 비트를 확인했다. 스크립트는 이를 명시적으로 제거하고 PGDATA 권한 0700을 검증한다. 검증 실패 시 local PG로 자동 복구되는 것도 확인했으며, 실패한 임시 Ceph 복사본은 성공한 이전과 백업 검증 뒤 정리했다.

## 상태 확인

Bastion에서 실제 Pod → PVC → CSI 연결과 로그인까지 확인한다.

```bash
~/.local/bin/kubectl -n keycloak get pods,pvc -o wide
~/.local/bin/kubectl get storageclass rook-resume-rbd
/opt/interview/.venv/bin/python /opt/interview/platform/verify.py
/opt/interview/.venv/bin/python /opt/interview/resume/verify.py
```
