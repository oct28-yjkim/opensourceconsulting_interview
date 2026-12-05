# 최소 Prometheus와 Ceph Dashboard 그래프

기존 Ceph Manager·exporter가 제공하는 지표를 단일 Prometheus가 수집한다. 사용자는 기존 [Ceph Dashboard](https://192.168.56.11:8443/ceph-dashboard/)에 `admin`으로 로그인해 확인한다. 이미 열려 있는 탭은 설정 적용 후 새로고침한다.

## 구성과 자원

| 항목 | 구성 |
|---|---|
| 버전 | Prometheus v3.16.0 |
| 배치 | Worker 2 · Deployment 1개 |
| CPU | requests 50m, limit 500m |
| 메모리 | requests 128Mi, limit 384Mi |
| 저장소 | 별도 `prometheus-data` RBD PVC 1Gi · 기존 Ceph pool 사용 |
| 수집 주기 | 15초 |
| 보관 제한 | 24시간 또는 TSDB block 256MB 중 먼저 도달하는 조건 |
| 접근 | 내부 ClusterIP 9090 · Ceph Manager에서만 접근 허용, 자체 수집 허용 |

추가 VM·디스크를 생성하지 않는다. Prometheus Operator·Grafana·Alertmanager·node-exporter는 설치하지 않는다. Kubernetes 서비스 검색 대신 기존 Ceph Service 이름을 고정하여 API 토큰과 ClusterRole도 필요 없다. 신규 지표는 설치 이후부터 쌓이며 이전 시간대의 그래프가 비어 있는 것은 정상이다. 트래픽이 적으면 IOPS와 처리량이 0으로 표시될 수 있다.

보관 크기 제한은 TSDB block 기준이며 WAL과 head 메모리/디스크까지 256MB로 제한한다는 뜻은 아니다. 이를 위해 PVC에는 1Gi를 배정했다. RBD는 이력서와 별도 이미지지만 같은 단일 Ceph OSD를 사용한다. Ceph 장애 시 Prometheus 저장소도 영향을 받으며 별도의 장애 감시용 HA 구성은 아니다. VM 정상 종료/부팅과 Pod 재시작 시 PVC는 유지하고 `vagrant destroy`는 데이터를 삭제한다.

```mermaid
flowchart LR
    B["브라우저 · HTTPS"] --> D["Ceph Dashboard · Worker 1"]
    D -->|"내부 query_range API"| P["Prometheus · Worker 2<br/>15초 수집 · 24시간 보관"]
    P -->|"9283 /metrics"| M["Ceph Manager<br/>용량 · pool · 상태"]
    P -->|"9926 /metrics"| E["기존 Ceph exporter<br/>성능 카운터"]
    P --> V["prometheus-data PVC · 1Gi<br/>기존 Ceph RBD"]
```

## 실행과 검증

기존 Ceph가 준비된 상태에서 Windows PowerShell로 실행한다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab monitoring
```

이 명령은 Prometheus와 NetworkPolicy를 적용하고 설정 문법을 `promtool`로 검사한다. 이어서 Dashboard의 `PROMETHEUS_API_HOST`를 다음 주소로 설정하고 실제 그래프 API를 조회한다.

```text
http://interview-prometheus.rook-ceph.svc.cluster.local:9090
```

`resume` 설치에도 같은 단계가 포함된다. 재실행은 기존 PVC를 재사용한다. Prometheus ConfigMap이 바뀌면 설정 해시가 변경되어 Pod를 재시작한다. 최신 설정은 `vagrant/payload/resume/monitoring.yaml`, 적용·검증 코드는 같은 폴더의 `monitoring.py`에 있다. Prometheus는 bootstrap 스크립트가 관리하며 이력서 Argo CD Application의 관리 범위에는 포함하지 않는다.

Bastion에서 검증만 실행하려면:

```bash
/opt/interview/.venv/bin/python /opt/interview/resume/monitoring.py --verify-only
~/.local/bin/kubectl -n rook-ceph get deployment interview-prometheus
~/.local/bin/kubectl -n rook-ceph get pvc prometheus-data
~/.local/bin/kubectl -n rook-ceph top pod -l app=interview-prometheus
```

검증기는 Dashboard와 같은 HTTPS 인증 API를 사용한다. `ceph-mgr`, `ceph-exporter`, `prometheus` 수집 대상이 모두 UP인지 확인하고, 현재 Ceph v20.2.4 화면 소스에 정의된 다음 쿼리가 최근의 유효한 시계열 값을 반환하는지 검사한다.

- 사용 용량
- 읽기·쓰기 IOPS
- 읽기·쓰기 지연 시간
- 읽기·쓰기 처리량
- 복구 처리량
- nearfull·full 임계값

초기 rate 계산에는 여러 샘플이 필요하므로 검증기는 최대 3분간 기다린다. CLI 검증은 화면이 사용하는 API와 데이터를 검증하며 브라우저를 직접 조작하지 않는다. Grafana 임베드 화면이나 Alertmanager 경보·silence 기능은 이번 범위에 포함하지 않는다.

## 기존 오류의 원인

이전에는 `PROMETHEUS_API_HOST`가 빈 문자열이어서 Dashboard가 서버 주소 없이 `/api/v1/query_range`만 요청했다. 그 결과 `No schema supplied` / `Could not reach Prometheus API` 오류가 발생했다. Prometheus를 설치하고 위 내부 URL을 지정하면 올바른 서버에 쿼리가 전달된다.

CephCluster의 `monitoring.enabled: false`는 이 구성에서 의도적이다. 이 스위치는 Rook의 Prometheus Operator/ServiceMonitor 연동을 대상으로 하며, standalone Prometheus 설치 여부를 뜻하지 않는다. 현재 Manager와 Ceph exporter의 Service를 직접 수집하므로 Operator CRD를 추가할 필요가 없다.

Ceph의 `POOL_NO_REDUNDANCY` 및 구형 CSI 인증키 관련 `HEALTH_WARN`은 모니터링 연결 오류와 별개이며 그대로 표시한다. [기존 실습 구성의 경고 설명](resume.md#버전과-최소-ceph-구성)을 참고한다.

## 실제 검증 기록

2026-12-05 기존 Vagrant 환경에서 `lab.ps1 monitoring` 실행이 성공했다. 공식 이미지가 실행되고 `promtool check config`를 통과했으며 수집 대상 3개가 모두 UP으로 확인됐다. Ceph Dashboard의 실제 HTTPS API에서 8개 활용도 그래프와 2개 용량 임계값이 최근 유효한 시계열을 반환했다.

Prometheus Pod를 재시작한 뒤, 재시작 전의 특정 시점에 조회한 용량 값과 다시 조회한 값이 정확히 일치했다. PVC UID도 유지됐다. 설치 직후 측정된 메모리 사용량은 약 34MiB였으며 이후 시계열과 쿼리 양에 따라 달라진다. 이는 상한 384MiB와 구분한다.

근거: [Prometheus 릴리스](https://github.com/prometheus/prometheus/releases/tag/v3.16.0), [Prometheus 저장소 보관 정책](https://prometheus.io/docs/prometheus/latest/storage/), [Ceph Prometheus 모듈](https://docs.ceph.com/en/tentacle/mgr/prometheus/), [Dashboard Prometheus 연결](https://docs.ceph.com/en/tentacle/mgr/dashboard/), [Ceph v20.2.4 그래프 쿼리](https://github.com/ceph/ceph/blob/v20.2.4/src/pybind/mgr/dashboard/frontend/src/app/shared/enum/dashboard-promqls.enum.ts).
