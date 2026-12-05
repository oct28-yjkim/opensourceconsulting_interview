# AWS 실제 검증 기록

2026-12-05(KST), `codex/aws-kubespray`의 EC2 기반 환경에서 실행한 결과다. 로컬 VM의 이전 결과와 구분한다. 사용자 선택에 따라 AWS에 새 계정을 생성했으며 기존 DB·인증 비밀값은 전송하지 않았다.

| 검사 | 결과 |
|---|---|
| Terraform | 25개 자원 신규 생성, EC2 4대 상태 검사 통과, gp3 합계 100GiB |
| 코드 검사 | Python 기존 테스트 11개, Terraform mock 테스트 2개, Python 구문·Kustomize 렌더·비공개 파일 제외 검사 통과 |
| Kubernetes | CP 1 + Worker 2 모두 Ready, Cilium·Envoy·CoreDNS 정상 |
| 네트워크 | worker2 임시 Pod에서 DNS 조회 및 worker1 Pod IP HTTP 응답 검증 통과 |
| Ceph | MON/MGR/OSD 각 1, RBD CSI 정상, 모든 키 AES256K, 허용 암호도 AES256K로 제한 |
| 데이터 볼륨 | PostgreSQL 4Gi, 이력서 1Gi, Prometheus 1Gi 모두 Ceph RBD Bound/Retain |
| 플랫폼 | 새 Keycloak 관리자·realm 유지, Argo 로컬 관리자·operator SSO 로그인 통과 |
| 이력서 | viewer 로그인, 원본 HTML/PDF SHA256, PDF Range, 로그아웃, PUT/DELETE 거부 통과 |
| 권한 | service-resume, API token 미마운트, 읽기 전용 PVC, 직접 Service 우회 차단, viewer Argo 관리 거부 통과 |
| 모니터링 | Prometheus 3개 대상 UP, Ceph Dashboard 그래프 8개·용량 기준 2개 현재 데이터 확인 |
| 외부 접근 | PC에서 공인 TLS/IP SAN 검증, OIDC discovery, Argo UI, 관리 HTTP 경로 비공개 확인 |
| 관리 포트 | CP·worker1·worker2의 22/6443/2379/10250/5432/7000/30000, 총 21개 외부 TCP 연결 실패 확인 |
| 인증서 | ACME staging 및 정식 발급, 정식 갱신 1회, 외부 인증서 serial 변경 확인 |
| DB 복원 | 새 AWS DB의 논리 백업을 별도 임시 DB로 복원, realm/user/client 수·사용자 식별 해시 일치 |
| Pod 재생성 | PG·이력서·Prometheus 재생성 후 동일 PVC/PV 유지, 로그인·원본 PDF·과거 지표 유지 |
| 관리 콘솔 | private master realm URL, PKCE 로그인·callback·관리 API를 CLI로 검증(Chromium loopback 쿠키 정책 적용) |
| GitOps 복귀 | `a82788d` → 이전 `3a2635b` → AWS 브랜치 복귀, 두 Deployment template 변경과 Synced/Healthy 확인 |
| 워커 재부팅 | worker1·worker2 각각 새 boot ID 확인, 같은 PVC 유지, 전체 상태 검사 통과 |
| 최종 인프라 | Terraform plan 변경 없음, 실행 EC2 4대, 암호화 EBS 5개·100GiB 확인 |
| 최종 기능 재검사 | 모니터링 수정 후 전체 deep 검사, private 관리자 PKCE, PG heap/index 무결성, 외부 TLS·관리 포트 검사 모두 통과 |
| Argo 계정 전환 | 실제 브라우저의 viewer 세션으로 빈 목록 재현, operator 목록에 resume 포함 확인, Argo 로그아웃 이후 Keycloak 로그인 폼 재표시 확인 |

인증서의 외부 serial은 `05EC35359FD4368029110286C3454452688F`에서 `05F372DB62E80CBA31A47DF6B3BA841CF202`로 변경됐다. 후자의 만료는 2026-12-12 03:32:12 KST이며 갱신 CronJob은 6시간마다 만료 조건을 확인한다. 검증은 1회 수동 갱신과 외부 반영을 확인한 것으로, 여러 날의 자동 갱신 관찰을 대신하지 않는다.

새 AWS DB 백업과 복원 보고서는 Bastion의 `/home/ubuntu/.local/share/interview-lab/web/aws-backups/20261205T033148Z/`에 0700/0600으로 보관했다. 임시 복원 DB는 비교 후 삭제했고 실제 DB는 복원 대상이 아니었다. 별도 매체의 정기 백업은 아직 구성하지 않았다.

## 설치 중 수정한 사항

초기 inventory의 Kubernetes 버전 표기와 localhost 권한 문제를 수정했다. 이미 초기화된 API가 CNI 없이 Ready를 기다리는 조건에서는 API 상태를 확인하고 Kubespray의 원래 worker join/CNI/addon 역할만 이어 실행했다. 클러스터를 초기화하거나 디스크를 지우지 않았다.

Bastion의 strict SSH 확인을 위해 인증된 노드 연결에서 읽은 공개 호스트키를 등록했다. AWS Linux `7.0.0-1018-aws`와 Ceph CSI `v3.18.1`을 확인한 뒤 CSI 키를 AES256K로 변경했다. 모든 키 형식을 확인한 후 허용 암호를 제한했으며 인증 관련 경고가 사라졌다. [Rook 키 전환 절차](https://rook.io/docs/rook/latest-release/Storage-Configuration/Advanced/cephx-key-rotation/)

현재 허용한 Ceph 경고는 `.mgr`·`resume-pool` 복제 1로 발생하는 `POOL_NO_REDUNDANCY`뿐이다. 이를 숨기거나 HEALTH_OK로 기록하지 않는다.

재부팅 후 기능 검사에서 Dashboard의 Prometheus 주소가 빈 값으로 돌아간 것을 발견했다. 기존 설치는 Dashboard API에만 주소를 기록했고 Rook 선언에는 없었다. `CephCluster.spec.dashboard.prometheusEndpoint`를 설치·모니터링 코드에 추가하고, 모니터링 검사가 선언 값과 실제 Dashboard 값을 모두 확인하도록 수정했다. Rook이 관리하는 주소를 별도 API로 덮어쓰는 동작은 제거했다. 조정 완료 후 세 수집 대상과 10개 그래프·기준값 검사를 다시 통과했다. 유지보수 스크립트의 마지막 검사에도 `--deep`을 추가해 Pod Ready뿐 아니라 로그인·PDF·그래프를 검사한다. [Rook Dashboard Prometheus 설정](https://rook.io/docs/rook/latest-release/Storage-Configuration/Monitoring/ceph-monitoring/)

## 재부팅과 운영 보완

worker2의 첫 OS 재부팅에서 CSI 마운트 해제와 `lvm2-monitor` 종료 대기가 길어졌다. EC2 API의 재부팅으로 복구했으며 PostgreSQL은 정상 종료 기록을 유지했다. 재시작 때 런타임 통계 파일 재생성 경고가 있었지만 실제 DB의 `pg_amcheck --heapallindexed --parent-check` 검사에는 오류가 없었다. 모든 PVC를 유지한 상태에서 플랫폼·이력서·모니터링이 다시 Ready가 됐다.

호스트 `/etc/lvm/lvmlocal.conf`에서 `/dev/rbd*`만 스캔 대상에서 제외했고, 계획된 유지보수는 Pod drain → RBD 파일시스템 마운트 해제 확인 → EC2 API reboot → 새 boot ID 확인 → uncordon → 전체 상태 검사 순서로 바꿨다. worker1은 이 절차 이후 전체 상태 검사를 통과했다. worker2의 재검증에서는 OS 종료 지연이 재발하지 않았으며, CSI 리더 재선출과 Kubernetes 연결 재시도 대기 후 세 RBD 볼륨이 자동으로 다시 연결됐다. PostgreSQL 로그는 12:52:55 정상 종료와 12:59:18 서비스 준비를 확인했다. 이 과정에서 VolumeAttachment finalizer나 PVC를 강제 삭제하지 않았다. [AWS 재부팅 안내](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-reboot.html), [LVM 장치 필터](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/configuring_and_managing_logical_volumes/limiting-lvm-device-visibility-and-usage_configuring-and-managing-logical-volumes)

worker2에서는 DB → Keycloak → OAuth2 Proxy 기동과 컨테이너 재시도 대기까지 포함해 전체 서비스 복구에 약 13분이 걸렸다. 최종 기능 검사의 첫 240초 대기는 인증 프록시 준비 전에 끝났으므로 성공으로 기록하지 않았으며, 600초 대기로 다시 검증했다. 유지보수 스크립트의 전체 상태 검사는 두 워커 모두 통과했다. 단일 복제 환경에서 무중단 재부팅이나 짧은 복구 시간을 보장하지 않는다.

12:57 KST AWS 점검에서 최신 CPU credit 잔량은 Bastion 20.08, CP 3.36, Worker 1 11.49, Worker 2 17.92였다. 12:38 점검보다 모두 증가했지만 설치 직후 CP 잔량이 작으므로 장시간 부하 시 관찰이 필요하다. Standard 모드는 credit 고갈 시 성능을 제한한다. 메모리·디스크 압력이나 서비스 복제 수 이상은 최종 전체 상태 검사로 확인한다.

최종 기능 검사 후 CPU 사용량은 CP 221m, Worker 1 273m, Worker 2 308m였고 메모리는 각각 1,904Mi, 2,058Mi, 1,991Mi였다. OS 디스크 잔여량은 Bastion 16GiB, CP 13GiB, Worker 1 9GiB, Worker 2 11GiB였다. 이 수치는 해당 시점의 관측값이며 부하 시험 결과는 아니다.

## 운영 한계

단일 AZ·단일 CP·단일 OSD인 실습 환경이며 HA가 아니다. PC 전원을 실제로 끄는 시험은 수행하지 않았다. 서비스와 갱신 작업은 AWS의 Kubernetes/EC2에서 실행하고 PC는 관리 접속에만 사용한다. 운영 기간 태그는 자동 종료 예약이 아니며 현재 자원은 과금 중이다.
