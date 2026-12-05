# Prometheus와 Ceph Dashboard 그래프

단일 Prometheus가 기존 Ceph Manager·exporter 지표를 수집하고 Ceph Dashboard가 내부 API로 조회한다. [전체 설치 순서](vagrant.md)의 플랫폼·이력서 설치 뒤 `monitoring`을 실행한다.

## 구성

| 항목 | 설정 |
|---|---|
| 버전 / 배치 | Prometheus 3.16.0 / Worker 2, Deployment 1개 |
| 자원 | requests 50m·128Mi, limits 500m·384Mi |
| 데이터 | `rook-ceph/prometheus-data` Ceph RBD PVC 1Gi |
| 수집 | 15초마다 `ceph-mgr`, `ceph-exporter`, `prometheus` |
| 보관 | 24시간 또는 TSDB block 256MB 한도 |
| 접근 | ClusterIP 9090, Ceph Manager와 자체 수집 허용 |

256MB는 TSDB block 한도이며 WAL·head까지 포함한 전체 디스크 한도가 아니다. PVC는 이를 고려해 1Gi로 배정했다. Operator·Grafana·Alertmanager·node-exporter는 설치하지 않았다. API 토큰 없이 기존 Service 주소를 고정 수집한다.

```mermaid
flowchart LR
    D["Ceph Dashboard"] -->|"내부 query_range API"| P["Prometheus · Worker 2"]
    P -->|"9283"| M["Ceph Manager"]
    P -->|"9926"| E["Ceph exporter"]
    P --> V["prometheus-data · RBD 1Gi"]
```

Dashboard의 `PROMETHEUS_API_HOST`는 `http://interview-prometheus.rook-ceph.svc.cluster.local:9090`이다. 외부 NodePort·Ingress로 Prometheus를 공개하지 않는다. Ceph가 중단되면 같은 Ceph에 의존하는 Prometheus 저장소도 영향을 받는다.

## 설치와 확인

[공통 `$lab` 경로](vagrant.md#공통-명령)를 정의한 Windows PowerShell에서 실행한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab monitoring
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage monitoring -Deep
```

설치기는 Ceph·플랫폼 선행 조건을 확인한 뒤 manifest를 적용하고 `promtool check config`, Dashboard API 주소 설정, 그래프 검증을 수행한다. 재실행은 기존 PVC를 재사용하며 ConfigMap의 수집 설정이 바뀌면 해시로 Pod를 갱신한다. `resume` 설치기는 이 단계를 호출하지 않는다.

검증기는 수집 대상 3개 UP과 Dashboard 사용량 그래프 8개·용량 기준 2개의 최근 유효 데이터를 확인한다. 초기 rate 계산에는 여러 샘플이 필요하므로 최대 3분 기다린다. 트래픽이 작으면 IOPS·처리량 0은 정상일 수 있다. 설치 이전 시간대의 데이터는 없다.

전체 `verify -Stage all -Deep`에서도 모니터링은 필수다. 단순 상태 점검은 Pod/PVC 준비 상태를 확인하며 실제 지표 유무 판정에는 `-Deep`이 필요하다.

## 오류 확인

`No schema supplied` 또는 `/api/v1/query_range` 오류가 발생하면 Dashboard의 API 주소와 Prometheus 준비 상태를 확인한다. 이전 발생 원인은 주소가 비어 있었기 때문이며 [구축 기록](history/2026-12-bootstrap.md)에 남겼다.

CephCluster의 `monitoring.enabled: false`는 Prometheus Operator/ServiceMonitor 연동을 사용하지 않는다는 뜻이다. 이 구성은 standalone Prometheus가 기존 Service를 직접 수집한다. [Ceph health 경고](resume.md#ceph-구성과-경고)와 모니터링 연결 오류는 구분한다.

구현: `vagrant/payload/resume/monitoring.yaml`, `monitoring.py`. 실행 결과와 재시작 시 데이터 유지 기록은 [제출 검증 결과](verification.md)와 [초기 구축 기록](history/2026-12-bootstrap.md)을 참고한다.
