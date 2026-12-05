# 제출용 문서·스크립트 정리 기록

2026-12-05의 정리 계획(`1efa47d`)을 구현한 기록이다. 현재 실행 명령은 [설치·점검 절차](../vagrant.md)를 기준으로 한다.

| 변경 | 결과 |
|---|---|
| 문서 역할 정리 | README는 진입점, vagrant는 단일 실행 절차, platform/resume/monitoring은 담당 구성 설명 |
| 과거 기록 분리 | 정상 설치 경로에서 장애 복구 명령을 분리해 [초기 구축 기록](2026-12-bootstrap.md)에 보존 |
| `check` 보강 | 필수 도구·소스·주소·VM 사양·포트 검사 실패 시 nonzero 종료. 메모리·공간은 조건에 따라 경고 |
| `help`, `verify` 추가 | 상태 조회와 `-Deep` 기능 검증을 구분. 필수 모니터링 누락·새 Ceph 경고를 실패 처리 |
| 설치 역할 분리 | `storage.py`가 Ceph, `install.py`가 이력서, `monitoring.py`가 Prometheus를 담당 |
| 가벼운 코드 갱신 | `sync`는 지정한 file/shell provisioner로 코드만 갱신. verify는 provisioning을 호출하지 않음 |
| 미사용 코드 제거 | `prepare-storage.py`를 원본·runtime·Bastion staging/payload에서 제거. 정확한 폐기 파일 목록만 사용 |
| PG 이전 도구 | `pg-ceph`는 기존 환경의 유지보수 명령으로 유지하며 기본 설치 순서에서 제외 |

Windows가 기존 VBoxHeadless 프로세스의 명령줄을 제공하지 않는 경우가 있었다. `check`는 해당 worker1 VM의 현재 VirtualBox 로그에 기록된 PID와 포트 소유자를 대조해 정상 실습 포트를 충돌로 판정하지 않도록 했다.

현재 Worker 2의 5GiB 디스크와 이전 local PVC/PV는 복구용으로 보존한다. 신규 환경 전용으로 디스크 선언을 줄이는 옵션은 적용하지 않았다. 이 변경은 현재 디스크 분리·삭제가 필요 없는 문서와 코드 정리에 한정한다.

Windows 폴더에만 있는 초기 AWS 초안, 기존 `docs/architecture.md` 변경, 비공개 이력서·계정·SQL 백업은 이 정리 커밋에 포함하지 않는다. SQL 백업은 Bastion에 보관한다.

실행한 검사와 재현 범위는 [제출 검증 결과](../verification.md)에 기록한다. 빈 환경의 전체 신규 설치와 기존 환경의 재적용 검증은 구분한다.
