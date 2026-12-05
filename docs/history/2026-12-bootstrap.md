# 초기 구축·장애 대응 기록

기록 범위: 2026-12-04~05의 최초 Vagrant 구축. 현재 설치 순서는 [실행 절차](../vagrant.md)를 따른다. 아래는 당시 증상·조치와 검증 결과다.

| 증상 | 확인한 원인·조치 | 재확인 |
|---|---|---|
| 일부 VM 첫 부팅 SSH timeout | 해당 VM의 VirtualBox 상태·로그 확인 후 CLI로 재부팅. 정확한 최초 지연 원인은 미확정 | VM 4대 running, Bastion에서 노드 3대 Ansible ping |
| Cilium 초기화 경로 권한 문제 | `kube_owner: root` 적용 | Cilium·Envoy·CoreDNS 준비 완료 |
| Ansible 로컬 작업까지 sudo 강제 | inventory의 `ansible_become` 제거, 원격 작업은 playbook `--become` 사용 | Kubespray 구문·실행 검증 |
| 부분 설치 뒤 CNI 없는 노드 대기 | API·etcd와 이미지 상태 확인 후 당시 남은 태그 실행 | 노드 3대 Ready, HTTP smoke 성공 |
| OIDC 토큰 만료 | VM 시간 차이 확인, systemd-timesyncd/NTP 구성 | 영구 관리자·operator·OIDC callback 성공 |
| CSI Pod의 ServiceAccount 누락 | Rook operator chart와 별도 CSI driver chart의 역할을 구분해 Driver·RBAC 적용 | Ceph RBD PVC Bound, 파일 읽기 성공 |
| Ceph 그래프 API의 URL 오류 | 빈 `PROMETHEUS_API_HOST`에 내부 Prometheus URL 설정 | 수집 3개 UP, 사용량 그래프 8개·용량 기준 2개 응답 |

부분 설치 복구 당시 `cluster.sh --skip-tags control-plane,download`를 사용했다. 이는 해당 시점의 복구 기록이며 새 설치에서는 기본 `cluster`를 실행한다.

## 당시 확인한 동작

- Vagrant 2.4.9·VirtualBox 7.2.22에서 VM 부팅·SSH·NTP, Kubespray inventory와 구문 검사 통과.
- Kubernetes 1.36.4·containerd 2.3.5·Cilium 1.20.2 설치. Windows HTTP → Worker 1 Gateway → Worker 2 Pod 응답 확인.
- Argo CD 로컬 관리자, Keycloak 영구 관리자, operator의 Argo CD SSO 성공. 익명 API 접근 차단.
- PostgreSQL·Keycloak Pod 재시작 뒤 기존 계정·realm·SSO 유지.
- viewer의 이력서 로그인·로그아웃·읽기 전용 접근과 내부 Service 우회 차단 확인. 이력서 Pod 재시작 후 파일 해시 유지.
- 샘플 콘텐츠로 관리자 게시의 백업·atomic 교체 검증 후 실제 비공개 HTML·PDF 게시. PDF 인증·원본 해시·Range 응답 확인.
- Prometheus 재시작 전후 특정 시점의 조회 값과 PVC UID 유지. 초기 관측 메모리 약 34MiB는 당시 측정값이며 고정 사용량이 아니다.
- PG의 local PV → Ceph 이전은 [별도 기록](../postgres-ceph.md)에 파일·DB 비교와 백업 경로를 보존했다.

초기 설치에는 위 복구 작업이 포함됐다. 전체 VM을 삭제하고 빈 환경에서 단일 명령으로 재설치한 검증은 수행하지 않았다. 웹 검증은 CLI의 HTTPS·쿠키·API 응답 기준이며 브라우저 화면 렌더링 자체를 확인한 결과는 아니다.
