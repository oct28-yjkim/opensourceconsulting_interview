# 제출 검증 결과

검증일: 2026-12-05 · 환경: Windows Vagrant·VirtualBox + 기존 Kubernetes 실습 클러스터

검증한 스크립트 커밋: `f00f572`.

현재 실행 절차는 [설치·점검 가이드](vagrant.md)다. 이 문서는 실제 실행한 검사, 유지된 데이터, 검증 범위를 기록한다.

## 실행 결과

| 항목 | 실행·확인 내용 | 결과 |
|---|---|---|
| CLI·사전 점검 | `help`, `check`, 잘못된 옵션 조합의 실패 처리 | 정상 도구·4개 VM·포트 소유 확인, 잘못된 옵션은 nonzero |
| Vagrant | `validate`, 지정된 payload provisioner의 `sync` | 실제 VirtualBox provider 검증·코드 갱신 성공 |
| 정적 검사 | PowerShell 파서, Bash 구문, Python AST, YAML 파싱 | 통과 |
| 회귀 검사 | `python3 -m unittest discover -s vagrant/tests -v` | 설정 검사 5개 + 검증기 검사 6개, 총 11개 통과 |
| 단계별 상태 | `verify -Stage all -WaitSeconds 60` | cluster·storage·platform·resume·monitoring 통과 |
| 전체 기능 | `verify -Stage all -WaitSeconds 60 -Deep` | 로그인·콘텐츠·권한·Ceph 그래프 통과 |
| 개별 재적용 | `storage → platform → resume → monitoring` | 각 명령 정상 종료, 이력서 단계에서 Ceph·Prometheus 재적용 없음 |
| 데이터 보존 | 변경 전 비공개 기준값과 변경 후 상태 비교 | 활성·복구용 PVC 4개 UID 동일, HTML/PDF 해시 동일, Keycloak 객체 수 동일 |
| 미사용 코드 | 폐기 목록의 정확한 경로 검사 | `prepare-storage.py` 원본·runtime·Bastion staging/payload에서 제거 |
| 문서 | 상대 링크·앵커·코드 블록·실제 CLI 명령 대조 | 현재 명령·단계·경로와 일치 |

회귀 검사는 필수 모니터링 누락, 기능 검사 실패, 오래된 Gateway condition, 새로운 Ceph 경고가 성공으로 처리되지 않는지 포함한다. 기본 상태 모드에서 기능 스크립트를 실행하지 않는 것도 검사했다.

API 조회 중 일시적인 timeout이 관측되어 실패가 표시됐으며, 제한된 대기를 사용한 재검증은 통과했다. 설치 선행 조건 검사에도 제한된 대기를 적용했다. 정상 기준을 낮추거나 실패를 무시하지 않았다.

## 기능별 증거

| 대상 | 확인 결과 |
|---|---|
| Kubernetes | cp1·worker1·worker2 Ready, Cilium·Envoy·CoreDNS 준비 |
| Ceph | cluster·pool Ready, CSI 준비, 기존 경고 4종 표시 |
| PG | `postgres-data-ceph` 4Gi, `rook-resume-rbd`·Ceph CSI·Retain 연결 |
| Keycloak | 영구 관리자 로그인, 사용자 3명·realm 2개·client 15개 유지 |
| Argo CD | 로컬 관리자 및 operator OIDC 로그인, 익명 관리 API 차단, resume Synced/Healthy |
| 이력서 | viewer 로그인, HTML·PDF 원본 해시, PDF Range 요청, 로그아웃 확인 |
| 접근 제어 | 파일 쓰기·삭제 거부, API 토큰 없음, service-resume의 변경·Secret 읽기 권한 없음 |
| 내부 우회 | 관계없는 검사 Pod의 resume-web·resume-auth 직접 접근 차단, 검사 Job 삭제 |
| 모니터링 | 수집 대상 3개 UP, Dashboard 사용량 그래프 8개·용량 기준 2개에서 최근 유효 데이터 |
| 백업 | 기존 local PVC/PV와 Bastion SQL 이전 백업 보존 |

콘텐츠 원문, 비밀번호, 토큰, SQL 백업은 이 문서와 공개 검증 로그에 포함하지 않는다. 실제 파일 비교 기준은 Bastion의 접근 제한 폴더에 보관했다.

## 재확인 명령

[공통 `$lab` 경로](vagrant.md#공통-명령)를 설정한 Windows PowerShell에서 실행한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all -WaitSeconds 300
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all -Deep
```

첫 명령은 상태 조회다. 두 번째는 로그인 세션·거부 검사 요청·임시 Job을 사용하는 기능 검증이며 서비스를 설치하거나 재시작하지 않는다. 새 코드를 받은 경우 `sync`를 먼저 실행한다.

## 검증 범위

이번 정리는 기존 환경에 코드를 갱신하고 설치 단계를 재적용한 결과다. 빈 VM 전체에서 처음부터 재설치하는 검증은 수행하지 않았다. 최초 설치의 복구 이력은 [구축 기록](history/2026-12-bootstrap.md)에 남겼다.

PG·이력서·Prometheus Pod 재시작 후 영속성 검증은 직전 구축·[PG 이전 작업](postgres-ceph.md)에서 수행했다. 이번 정리에서는 추가 재시작 대신 PVC UID·콘텐츠 해시·로그인 데이터의 보존을 비교했다.

웹 검증은 CLI HTTPS·쿠키·API 응답 기준이다. 브라우저 렌더링·제출 스크린샷·외부 인터넷 접속은 이번 검증 범위에 포함하지 않는다. 주소는 로컬 host-only이며 AWS 배포와 공개 인증서 갱신은 별도 2차 범위다.
