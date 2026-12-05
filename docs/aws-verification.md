# AWS 검증 기록

2026-12-05(KST), 기존 EC2 Kubespray 클러스터를 Argo CD 중심 배포로 전환했다. EC2·EBS·VPC를 추가 생성하지 않았으며, 로컬 Vagrant의 DB나 비밀값을 가져오지 않았다. 현재 AWS 계정과 데이터를 유지했다.

## 이번 전환에서 실행한 검사

| 검사 | 결과 |
|---|---|
| 사전 보호 | 전환 전 소스 백업 브랜치, 현재 AWS Keycloak DB 백업, 데이터·인증정보 비교 기준 저장 |
| 선언 검증 | AWS 플랫폼/Rook/CSI Helm 및 resume Kustomize 렌더, 현재 API 서버 dry-run 통과 |
| 기존 자원 인수 | namespace·Helm release·PVC 이름 유지, PVC 요청과 Deployment/StatefulSet 선택자 일치 |
| 배포 순서 | `lab` → `platform` → `resume`, 세 앱 Synced/Healthy 및 Sync 성공 |
| 설정 Hook | identity-configure, ceph-dashboard-configure, resume-seed 성공 |
| 재실행 | bootstrap 재실행 후 전체 기능 검사 통과, platform/resume 설정 Hook 재실행 성공 |
| 데이터 보존 | PVC UID/PV 이름, Ceph FSID, HTML/PDF SHA256, DB realm/user/client 수·계정 식별/비밀번호 해시, 기존 Secret 및 비공개 비밀번호 파일 해시 일치 |
| 빈 볼륨 | 실제 seed 스크립트를 임시 emptyDir에서 실행해 샘플 생성 확인, 재실행 시 기존 파일 보존 확인 후 Job 삭제 |
| 로그인 | Argo 로컬 admin, operator OIDC 로그인 및 lab/platform/resume 조회 성공, Argo 로그아웃 후 Keycloak 로그인 폼 재표시 |
| Pod 로그 | AppProject에 Pod·ReplicaSet 허용 후 operator의 platform/resume 리소스 트리와 실제 로그 스트림 확인, viewer 로그 접근 거부 확인 |
| 권한 | viewer는 lab/platform/resume 관리 API 접근 거부, 익명 요청은 로그인 필요 |
| 이력서 | 로그인 후 원본 HTML/PDF 일치, PDF Range 206, 쓰기·삭제 거부, 웹/Keycloak 로그아웃 |
| 컨테이너 격리 | 읽기 전용 이력서 볼륨, API token 미마운트, 불필요한 API 권한 없음, 다른 Pod의 Service 직접 접근 차단 |
| 모니터링 | Prometheus 3개 수집 대상 UP, Ceph Dashboard 그래프 8개와 용량 기준 2개 실제 데이터 확인 |
| 관리 콘솔 | SSH 터널의 Keycloak 관리 PKCE 로그인·callback·관리 API 통과, Ceph 관리자 로그인 통과 |
| 공개 경계 | 공인 TLS/IP SAN, OIDC discovery, Argo UI 정상; 관리 HTTP 경로 비공개, 노드 관리 포트 21개 외부 연결 불가 |
| 인증서 | GitOps CronJob에서 생성한 수동 Job이 갱신 조건 검사 성공, 아직 갱신 시점이 아니므로 재발급 없음 |
| 코드 | Python 구문, 공통 검증기 회귀 검사 6개, Terraform mock 검사 2개, private-file 제외 검사 통과; 렌더된 이미지 포함 20개 공개 이미지 ARM64 지원 확인 |
| 정리 | Python 서비스 중복 설치 경로·VM 전용 실행 파일·중복 문서 제거, AWS 체크아웃 기준 실행 경로 통일, 미사용 Dex/ApplicationSet/Notifications 기본 부가 자원 정리 |

인증정보와 데이터의 실제 값은 출력하거나 Git에 저장하지 않았다. 비교 기록과 DB 백업은 Bastion의 `/home/ubuntu/.local/share/interview-lab/web/aws-gitops-migration/`에 비공개로 보관한다. 정리 작업은 명시한 구형 코드 파일만 삭제하고 `.local`, venv, 인증정보, 실제 이력서, ACME state를 보존한다.

## 현재 점검 명령

WSL AWS 체크아웃에서 실행한다.

```bash
bash scripts/aws-lab.sh status
bash scripts/aws-lab.sh verify --deep
bash scripts/aws-lab.sh certificates
.venv/bin/python scripts/aws-external-check.py
```

Bastion에서는 `/opt/interview/.venv/bin/python /opt/interview/aws/verify-gitops.py`로 세 앱과 Hook 성공을 확인할 수 있다. `aws/verify-migration.py after`는 비공개 전환 전 기준과 비교한다. 서비스 설치와 별개로 읽기·기능 검사를 실행하며 불필요한 재시작은 하지 않는다.

## 유지한 AWS 설정과 한계

공개 443, 인증서 갱신 CronJob/RBAC와 `/var/lib/interview-acme`, 관리자 SSH 터널과 공개 경로 제한, Argo CD/Keycloak 로그아웃 연계를 유지했다. Rook 선언의 Prometheus 주소를 기준으로 Dashboard를 구성하며 별도 설치 코드가 값을 덮어쓰지 않는다.

Ceph는 AES256K를 사용하며 현재 허용한 경고는 단일 복제의 `POOL_NO_REDUNDANCY`다. 단일 AZ·CP·OSD 구성으로 HA가 아니다. 이번 검증은 기존 환경 전환과 재실행이며, 별도 새 클러스터 전체 구축이나 장기간 부하·갱신 관찰을 수행한 것은 아니다.

같은 날 전환 전에 수행한 DB 임시 복원, 워커 재부팅, RBD 마운트 해제 및 LVM 필터 검증은 [이전 AWS 검증 기록](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/ecb95fa57815305fe83fc1f86d1c6e9876a4d20d/docs/aws-verification.md)에 보존했다. 이번 전환을 위해 워커를 다시 재부팅하지 않았다. 정기 외부 백업은 별도 구성하지 않았으며 AWS 자원은 과금 중이다.
