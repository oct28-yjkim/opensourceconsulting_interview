# AWS EC2 / Kubespray 운영

2026-12-05 서울 리전에 구성한 면접·제출용 환경이다. AWS는 VM·네트워크·raw 디스크를 제공하고 Kubernetes와 서비스는 직접 운영한다. 원본 로컬 환경은 보존했다. 사용자의 선택에 따라 AWS에는 새 계정을 생성하며 기존 Keycloak DB와 인증 비밀값을 가져오지 않는다.

- 웹: <https://52.79.136.74/>
- Argo CD: <https://52.79.136.74/argocd/>
- Git: `oct28-yjkim/opensourceconsulting_interview`, `codex/aws-kubespray`
- AWS 실행 체크아웃: `/home/yjkim/work/opensourceconsulting_interview-aws`
- 실제 검증 결과: [AWS 검증 기록](aws-verification.md)

## 구성

| 노드 | 사설 IP | 사양 | 역할 |
|---|---|---|---|
| bastion | 10.42.10.5 | t4g.small, 2GiB | SSH 중계, 관리 CLI |
| cp1 | 10.42.10.10 | t4g.medium, 4GiB | Kubernetes API, etcd |
| worker1 | 10.42.10.11 | t4g.large, 8GiB | Cilium Gateway, Ceph, Argo CD |
| worker2 | 10.42.10.12 | t4g.large, 8GiB | PG, Keycloak, 이력서, Prometheus |

VPC `10.42.0.0/16`, public subnet `10.42.10.0/24`, AZ `ap-northeast-2a`. 모든 노드는 외부 다운로드용 IPv4가 있고 Bastion·worker1은 고정 EIP다. 노드 관리는 Bastion을 거쳐 사설 IP로 접속한다. Bastion SSH는 관리자 IP /32, worker1은 443 및 ACME용 80만 인터넷에 허용한다. EKS·RDS·ALB/NLB·NAT Gateway·AWS VPC CNI·AWS CCM·EBS CSI는 사용하지 않는다.

OS gp3 20GiB × 4, Ceph raw gp3 20GiB × 1로 총 EBS 100GiB다. Ceph 볼륨 ID를 NVMe serial과 비교하고 root/마운트/기존 서명이 있으면 설치를 중단한다. 단일 MON/MGR/OSD, pool 복제 1이므로 저장 노드 장애 시 서비스 중단이 발생한다. PG 4Gi, 이력서 1Gi, Prometheus 1Gi는 `rook-resume-rbd`이며 PV는 `Retain`이다.

| 구성요소 | 고정 버전 |
|---|---|
| Ubuntu ARM64 AMI | `ami-07cdb87b26b1fc53a` |
| Kubespray | v2.32.0, `9751ea6f63244e433a7a6263d9ecf381e57bb8e9` |
| Kubernetes / Cilium / Gateway API | 1.36.4 / 1.20.2 / 1.6.2 |
| Rook / Ceph / Ceph CSI Operator | v1.21.3 / v20.2.4 / v1.1.0 |
| Argo CD / Keycloak / PostgreSQL | v3.6.4 / 26.8.2 / 17.12-bookworm |
| OAuth2 Proxy / nginx / Prometheus | v7.15.6 / 1.28.0-alpine / v3.16.0 |
| Certbot / Terraform / AWS provider | v5.4.0 / 1.14.0 / 6.25.0 |

## 접속과 계정

AWS 계정은 새 비밀번호를 사용한다. 웹 열람은 `viewer`, Argo CD SSO는 `operator`, Keycloak 관리자는 `lab-admin`이다. 비밀번호는 Bastion의 `/home/ubuntu/.local/share/interview-lab/web/web-access.json`에 0600으로 보관하고 공개 Git이나 로그에 출력하지 않는다. viewer는 Argo CD 관리 권한이 없다.
이번 작업 PC에는 `.local/aws-access/web-access.json`으로 내려받았으며 해당 폴더는 현재 Windows 사용자만 접근하도록 제한했다. `scripts/aws-export-access.ps1`로 갱신할 수 있다.

Argo CD에서 앱이 비어 보이면 **User Info**에서 실제 사용자와 그룹을 확인한다. 이력서를 `viewer`로 본 뒤 SSO로 들어가면 같은 Keycloak 세션이 재사용될 수 있다. `viewer`/`resume-viewers`에는 앱 조회 권한이 없으며, 관리자는 **Log out → LOG IN VIA KEYCLOAK → operator** 순서로 전환한다. Argo CD 로그아웃은 Keycloak SSO도 종료하도록 연결했으며 이후 로그인 폼이 다시 나타나는 것을 검증한다. 현재 `lab`, `platform`, `resume` 세 Application을 관리한다. `operator`로 로그인하면 세 앱을 조회할 수 있다.

WSL의 AWS 체크아웃에서 다음 명령을 실행한다.

Pod 로그는 `operator`로 로그인한 뒤 `platform` 또는 `resume` Application의 리소스 트리에서 **Pod → LOGS**를 선택한다. 상위 `lab`은 자식 Application만 관리하므로 Pod가 없다. AppProject에는 Pod·ReplicaSet을 명시적으로 허용해야 하위 자원과 로그가 보인다. viewer의 앱·로그 접근은 계속 차단한다.

```bash
bash scripts/aws-lab.sh status
bash scripts/aws-lab.sh verify --deep
bash scripts/aws-lab.sh ssh
```

관리 화면은 각각 별도 터미널에서 터널을 유지한 상태로 연다.
Keycloak 관리 화면은 Chrome/Edge의 loopback Secure-cookie 처리를 기준으로 한다. 관리 realm의 frontend URL도 해당 터널로 고정했다. 외부 사용자 realm은 공인 HTTPS를 유지한다.

```bash
bash scripts/aws-lab.sh ceph-tunnel
# http://127.0.0.1:17000/ceph-dashboard/
bash scripts/aws-lab.sh keycloak-tunnel
# http://127.0.0.1:18081/auth/admin/master/console/
```

Keycloak 공개 라우트는 interview realm과 로그인 정적 리소스만 허용한다. Ceph Dashboard와 Prometheus는 공개 라우트가 없다. Bastion 접속 주소는 `.local/ssh_config`에 있으며 개인키도 `.local/`에만 있다. 관리자 공인 IP가 변경되면 Terraform `admin_cidr`를 새 /32로 갱신해 plan 검토 후 적용한다.

## 배포와 운영 경계

클러스터 기반은 Kubespray, 서비스는 Argo CD가 관리한다. bootstrap은 EBS 디스크·시간 동기화 검사, Secret·TLS·Argo CD·AppProject와 상위 `lab` Application만 준비한다. `platform`은 Rook·CSI 공식 Helm 차트 및 `gitops/platform` 차트를 사용하고, `resume`은 `gitops/aws/resume`을 사용한다. Helm release 이름과 기존 PVC 이름은 유지한다.

`lab`의 wave 10은 platform, wave 20은 resume이다. 자식 Application이 Synced·Healthy이고 Sync/Hook이 성공해야 다음 wave로 넘어간다. 플랫폼 내부는 Operator/CSI(0) → Ceph(10) → Pool/StorageClass(20) → PVC/Gateway(25) → PG(30) → Keycloak(40) → 계정 Job(50) → Prometheus(60) → Dashboard 검증 Job(70) 순서다. 계정 Job은 내부 Keycloak Service로 접속하며 전용 Pod label을 NetworkPolicy에서 허용한다. 공개 관리 경로는 열지 않는다.

platform의 자동 prune은 끈다. Ceph·StorageClass·PVC에는 Prune/Delete 보호가 있다. resume의 초기화 Job은 기존 HTML/PDF를 덮어쓰지 않고, 빈 PVC에만 공개 샘플 HTML을 넣는다. 실제 이력서 게시가 필요하면 비공개 content를 준비한 뒤 명시적으로 `resume-publish`를 실행한다.

AWS 키는 Windows DPAPI 저장본을 실행 프로세스 환경변수로만 넘기며 EC2로 복사하지 않는다. Terraform state는 WSL의 `infra/terraform.tfstate`를 보존한다. Linux 스크립트는 실행한 체크아웃을 기준으로 경로를 결정한다. Windows 인증·접속 보조 스크립트의 WSL 경로는 다른 PC에 맞게 조정한다.

새 설치는 `aws-preflight` → `aws-prepare` → `aws-plan` → 검토한 `aws-apply` → `aws-cluster` → `aws-runtime` → `aws-lab.sh bootstrap` 순서다. `gitops/aws/bootstrap-values.yaml`, `platform-values.yaml`의 공인·사설 주소를 실제 Terraform 출력에 맞춰 설정한다. 플랫폼 공개 IP가 바뀌면 resume의 OIDC/라우팅 값도 맞춘다. 이미 생성된 환경의 재실행에는 Terraform apply가 필요하지 않다.

```bash
# 현재 Git 코드만 동기화. .local 인증정보와 실제 콘텐츠는 보존한다.
bash scripts/aws-sync-runtime.sh
# Secret·Argo CD·상위 앱 bootstrap 재실행 및 전체 기능 검사
bash scripts/aws-lab.sh bootstrap
# 읽기 및 기능 검사만 실행
bash scripts/aws-lab.sh verify --deep
```

전환 전 소스는 `codex/backup-before-aws-platform-gitops-20261205`에 보존했다. 기존 배포를 전환할 때는 먼저 PVC UID/PV·Ceph FSID·HTML/PDF·DB 계정과 비밀번호 해시·Secret 해시를 비공개 기록하고 AWS DB를 백업했다. `aws/verify-migration.py after`는 이 기록과 비교한다. 백업 파일을 Git에 게시하지 않는다.

`aws/recover-cni.yml`은 API 초기화 뒤 CNI 설치 전에 중단된 초기 설치만 복구하는 제한된 도구다. API가 정상이고 Cilium이 없는 경우만 허용한다. 일반 설치나 정상 클러스터 재적용에는 사용하지 않는다.

노드 유지보수는 PC의 AWS 인증 환경에서 `scripts/aws-maintenance.sh worker2`처럼 실행한다. 네트워크가 살아 있을 때 먼저 Pod를 종료하고 RBD 파일시스템 마운트 해제를 확인한 다음 EC2 API로 재부팅한다. 단일 저장소 실습 환경의 중단을 전제로 `drain --disable-eviction`을 사용하므로 운영용 HA 절차로 그대로 재사용하지 않는다. OS가 돌아와도 CSI 리더 선출·볼륨 연결 재시도·인증 서비스 시작까지 수 분이 더 걸릴 수 있다. 실패하면 상태를 확인하고 필요한 경우 해당 노드를 `kubectl uncordon`한다. [AWS 재부팅 권장 방식](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-reboot.html)

## HTTPS 갱신

Certbot shortlived IP 인증서를 사용한다. worker1 hostNetwork Job이 TCP 80에서 ACME 검증을 수행하고 제한된 ServiceAccount가 지정 TLS Secret만 갱신한다. 운영 CronJob `platform-gateway/acme-renewer`는 UTC `17 */6 * * *`(한국 시간 03:17, 09:17, 15:17, 21:17)에 실행한다. 미갱신 상태에서 유효기간이 짧으므로 Job 실패와 외부 인증서 만료를 확인한다.

```bash
# 정상 갱신 조건 검사와 Secret 반영
bash scripts/aws-lab.sh certificates
# 필요할 때만 일회성 강제 갱신 검증; 반복 발급 제한에 주의
bash scripts/aws-lab.sh certificates-renew-test
```

ACME 계정·인증서 state는 worker1 `/var/lib/interview-acme`에 있다. 이 경로와 Terraform state·SSH 개인키·Bastion의 비공개 계정 state는 각각 보호해 백업한다. staging 인증서는 별도 Secret을 써서 운영 TLS를 덮어쓰지 않는다. PC는 서비스·갱신 실행에 관여하지 않는다.

## 비용과 종료

AWS Price List에서 확인한 서울 Linux on-demand 단가로 14일 EC2 약 $76.88, gp3 100GiB 약 $4.26, IPv4 4개 $6.72, 합계 **약 $87.85**다. 세금·트래픽·추가 백업·환율은 제외하며 무료 크레딧도 차감하지 않았다. T4g Standard 모드이므로 CPU credit 고갈은 추가 과금 대신 성능 제한으로 나타날 수 있다.

`ExpiresOn=2026-12-19`는 태그이며 자동 종료 예약이 아니다. 해당 일자 이후에도 직접 정리하기 전까지 과금된다. EC2 중지만으로 EBS·EIP 과금이 사라지지 않는다.

종료 전 새 AWS Keycloak DB 논리 백업, 이력서 원본, 계정 state, ACME state, etcd snapshot을 보존하고 복원 가능 여부를 확인한다. `terraform plan -destroy`로 대상을 검토한다. 데이터 EBS에는 `prevent_destroy=true`가 있어 전체 삭제가 중단되도록 했다. 데이터 보존·삭제 선택을 확정한 뒤 보호 설정과 Terraform state를 함께 조정하고, 생성한 EC2·EBS·EIP·snapshot 잔존 여부를 AWS API로 확인한다. 이 문서는 자원 삭제를 실행하지 않는다.
