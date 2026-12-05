# AWS EC2 기반 Kubespray 배포 계획

작성일: 2026-12-05 · 상태: 최초 설계 기록. 이후 실행 요청으로 AWS 배포 진행, 실제 결과와 명령은 [AWS 운영 문서](aws.md)를 기준으로 확인한다.

목표는 현재 Vagrant에서 동작하는 이력서 서비스를 **EC2 위에 새로 구성한 자체 관리 Kubernetes 클러스터**에서 재현하는 것이다. AWS는 서버·네트워크·블록 디스크를 제공하고, Kubernetes 설치·업그레이드·인증·스토리지 운영은 Kubespray와 기존 오픈소스 구성으로 수행한다. 서비스는 배포 후 PC가 꺼져 있어도 동작해야 한다.

참조 채팅 `Opensourceconsulting`과 현재 작업 폴더의 설정·문서를 기준으로 작성했다. 참조 채팅에서 로컬 제출용 정리가 진행 중이므로, 구현을 시작할 때 그 작업의 최종 커밋을 기준으로 고정한다. 이번 계획 작성에서는 실행 중인 클러스터 상태를 다시 조회하거나 AWS 계정에 접속하지 않았다.

## 1. 이번 배포의 기준

| 항목 | 적용할 기준 |
|---|---|
| 목적·기간 | 외부에서 접근 가능한 면접·제출용 환경, 기존 약 2주 운영 가정 유지 |
| 클러스터 | Control Plane 1대 + Worker 2대, Bastion 1대 |
| AWS 사용 범위 | VPC·Subnet·Security Group·EC2·EBS·Elastic IP·Internet Gateway |
| Kubernetes | Kubespray, containerd, Cilium VXLAN, Gateway API |
| 서비스 | Argo CD, Rook-Ceph, PostgreSQL, Keycloak, OAuth2 Proxy, 이력서, Prometheus |
| 데이터 | PG 4Gi, 이력서 1Gi, Prometheus 1Gi를 Ceph RBD PVC에 저장 |
| 외부 주소 | 기존 요청대로 도메인 없이 `https://<WORKER1_EIP>/` |
| 관리 | SSH Bastion 및 터널, CLI 중심 운영 |
| 가용성 | 단일 AZ·단일 Control Plane·Ceph 복제 1인 실습 구성 |

최신 로컬 상태의 근거는 [README](../README.md), [플랫폼 문서](platform.md), [PG Ceph 이전 기록](postgres-ceph.md), [모니터링 문서](monitoring.md)다. 기존 [AWS 아키텍처](architecture.md)와 [초기 배포 계획](../DEPLOYMENT_PLAN.md)의 PG 전용 5GiB EBS, CP 2GiB, Worker 2 4GiB, 12만 원 견적은 이번 안에 그대로 적용하지 않는다. 이 AWS 전환의 설계 기준은 이 문서이며 기존 문서의 통합은 구현 단계에서 수행한다.

## 2. AWS와 직접 운영할 영역

| 구분 | 담당 |
|---|---|
| 서버·주소·디스크 생성 | Terraform으로 AWS 자원 관리 |
| OS 준비·클러스터 구성 | Ansible/Kubespray로 Kubernetes·etcd·containerd·Cilium·Gateway API CRD 설치 |
| 스토리지 제공 | EC2에 연결한 raw EBS를 Rook-Ceph OSD로 사용하고, Ceph CSI가 앱 PVC 제공 |
| HTTPS 진입점 | Worker 1의 Cilium Gateway가 TLS 종료와 HTTPRoute 처리 |
| 로그인·DB·모니터링 | 클러스터 내부의 Keycloak·PostgreSQL·Prometheus 직접 운영 |
| 앱 배포 | Argo CD가 AWS 전용 Git 경로 동기화 |

EKS, AWS VPC CNI/ENI IPAM, AWS Load Balancer Controller, EBS CSI, RDS는 이 안의 구성요소가 아니다. EBS를 서버의 디스크처럼 연결하므로 애플리케이션 PVC에는 AWS EBS StorageClass 대신 기존 `rook-resume-rbd`를 사용한다.

Kubespray의 cloud provider는 미설정인 일반 서버 방식으로 구성한다. AWS CCM을 설치하지 않는 상태에서 `cloud_provider: external`만 설정하지 않는다. 정확한 변수와 지원 범위는 고정할 Kubespray 태그에서 확인한다. [Kubespray 변수 문서](https://github.com/kubernetes-sigs/kubespray/blob/master/docs/ansible/vars.md)

이는 Kubernetes 운영 방식이 온프레미스와 유사하다는 의미다. AWS VPC의 네트워크 특성과 EBS의 디스크 특성까지 물리 서버와 같아지는 것은 아니다.

## 3. 권장 토폴로지와 서버 사양

```mermaid
flowchart TB
    U["외부 사용자"] --> E["Worker 1 Elastic IP :443"]
    A["관리자 PC / WSL"] --> B["Bastion · SSH 중계"]
    subgraph AWS["AWS 서울 · 단일 AZ · VPC"]
        B --> CP["cp1 · Kubernetes API / etcd"]
        B --> W["Worker 1 / Worker 2 · 사설 IP 관리"]
        subgraph K8S["Kubespray Kubernetes · Cilium VXLAN"]
            E --> G["Worker 1 · Cilium Gateway / TLS 종료"]
            G -->|"/ 및 /oauth2"| O["OAuth2 Proxy"]
            O --> R["이력서 · service-resume"]
            G -->|"/auth"| K["Keycloak"]
            G -->|"/argocd"| CD["Argo CD · 운영자 권한"]
            O -. "OIDC" .-> K
            CD -. "OIDC" .-> K
            K --> PG["PostgreSQL"]
            R --> C["Ceph RBD · Worker 1"]
            PG --> C
            P["Prometheus"] --> C
            C --> D["Ceph 전용 raw EBS"]
        end
    end
```

OIDC 점선은 연동 관계다. 실제 로그인에는 브라우저의 리다이렉트와 콜백도 포함된다. Ceph Dashboard와 Prometheus 관리 화면은 관리 터널로 접근한다.

| 노드 | EC2 후보 | vCPU / RAM | OS EBS | 추가 EBS | 주요 역할 |
|---|---|---|---|---|---|
| bastion | t4g.small | 2 / 2GiB | gp3 20GiB | 없음 | SSH 중계, 관리 접근 |
| cp1 | t4g.medium | 2 / 4GiB | gp3 20GiB | 없음 | API·etcd·제어 구성요소 |
| worker1 | t4g.large | 2 / 8GiB | gp3 20GiB | raw gp3 20GiB | Gateway·Argo CD·Ceph |
| worker2 | t4g.large | 2 / 8GiB | gp3 20GiB | 없음 | Keycloak·PG·이력서·OAuth2 Proxy·Prometheus |

총 EC2 4대, RAM 22GiB, EBS 100GiB다. Cilium·CSI 등의 DaemonSet은 필요한 여러 노드에서 실행된다. 위 배치는 주 워크로드의 배치 기준이며 용량 보장은 배포 후 측정한다.

참조 채팅의 로컬 측정에서 3GiB CP의 메모리 여유가 작았으므로 CP는 4GiB로 시작한다. Worker 2는 현재 로컬의 6GiB보다 작게 줄이지 않고 8GiB로 잡는다. 기존 ARM64 초안을 이어받되, **전체 이미지와 설치 바이너리의 ARM64 지원 확인을 인프라 생성 전 필수 조건**으로 둔다. 이력서 이미지뿐 아니라 Rook/Ceph·CSI sidecar·검증 Job까지 확인한다. 지원되지 않는 항목이 있으면 임의의 태그 변경 대신 Ubuntu AMD64와 동급 x86 인스턴스로 일괄 변경하고 견적을 다시 낸다. [T4g 사양](https://aws.amazon.com/ec2/instance-types/t4/)

AMI ID·Kubespray commit·컨테이너 이미지 digest를 기록한다. 로컬의 Kubespray v2.32.0 / Kubernetes 1.36.4 / Cilium 1.20.2 / Gateway API 1.6.2를 **재현성 기준 후보**로 사용하고, 구현 전 지원·보안·호환성을 확인해 AWS 버전 목록을 확정한다. 이를 현재 최신 버전이라는 뜻으로 사용하지 않는다.

## 4. 네트워크와 외부 접근

기본안은 초기 AWS 초안의 저비용 구성을 유지한다. VPC `10.42.0.0/16`, public subnet `10.42.10.0/24`, 단일 AZ에 4대를 배치한다. Bastion `.5`, CP `.10`, Worker 1 `.11`, Worker 2 `.12`를 사설 IP 설계값으로 사용한다. Pod `10.234.0.0/16`, Service `10.233.0.0/18`과 겹치지 않으며 실제 PC/VPN 대역과도 사전 대조한다.

모든 서버에 공인 IPv4를 두어 Internet Gateway로 패키지·이미지를 내려받고, 노드 간 통신은 사설 IP를 사용한다. Worker 1과 Bastion은 EIP, CP와 Worker 2는 자동 할당 공인 IP로 총 4개다. Public subnet이어도 관리 포트를 인터넷 전체에 허용하지 않는다. 이 방식은 private subnet 구성이 아니다. [AWS 인터넷 게이트웨이](https://docs.aws.amazon.com/vpc/latest/userguide/VPC_Internet_Gateway.html)

| 경로 | 정책 |
|---|---|
| 인터넷 → Worker 1 TCP 443 | 웹 서비스·로그인 허용 |
| 인터넷 → Worker 1 TCP 80 | ACME HTTP-01 검증용으로 예약 |
| 관리자 공인 IP /32 → Bastion TCP 22 | 관리 SSH |
| Bastion → 노드 TCP 22, CP TCP 6443 | Ansible·관리 터널 |
| Kubernetes 노드 상호 간 | cluster SG 내부 통신 허용, 다른 서버에 동일 SG 재사용 금지 |
| 인터넷 → API·etcd·kubelet·Ceph·DB·NodePort | 허용하지 않음 |

Cilium은 기존 VXLAN overlay를 유지한다. Pod 대역의 VPC 라우트 등록이나 ENI IPAM을 추가하지 않는다. UDP 8472와 MTU, 노드 간 Pod 통신, DNS, 외부 이미지 다운로드를 검증한다. 기본 encapsulation은 노드 간 IP/UDP 연결을 이용한다. [Cilium routing](https://docs.cilium.io/en/stable/network/concepts/routing/)

AWS VPC에 MetalLB L2 광고나 keepalived VIP를 그대로 옮기는 설계는 사용하지 않는다. 외부 진입 주소는 Terraform이 할당한 Worker 1 EIP로 고정한다. Cilium `hostNetwork`와 `lab.interview/edge=true` 노드 선택으로 Worker 1에서만 Gateway listener를 열고, 443 사용에 필요한 Envoy의 `NET_BIND_SERVICE` 설정을 적용한다. EIP를 EC2 OS의 NIC 주소로 직접 설정하지 않는다. [Cilium host network](https://docs.cilium.io/en/stable/network/servicemesh/gateway-api/gateway-api/#host-network-mode)

노드에 공인 IP가 없어야 하는 조건까지 요구된다면 별도 확장안으로 CP·Worker를 private subnet에 배치하고, public edge 서버와 outbound NAT/프록시를 추가한다. 이 경우 인터넷 출구·진입 프록시·추가 비용을 포함해 네트워크 설계를 변경해야 한다. 이번 기본안은 기존 외부 접근·비용 조건에 맞춘 구성이다.

## 5. HTTPS·OIDC 변경

외부 기준 주소를 기존 `https://192.168.56.11:8443`에서 `https://<WORKER1_EIP>`로 바꾼다. Keycloak hostname/issuer, OAuth2 Proxy callback·cookie 설정, Argo CD URL·OIDC callback, 각 HTTPRoute를 한 세트로 생성한다.

| 경로 | 공개 범위 |
|---|---|
| `/`, `/resume.pdf`, `/oauth2/` | 이력서·PDF는 로그인 보호, OAuth2 처리 경로는 필요한 범위 공개 |
| `/auth/` | Keycloak 로그인·OIDC, 관리 API/UI는 별도 제한 |
| `/argocd/` | 운영자 SSO/RBAC 적용, viewer의 관리 권한 거부 검증 |
| `/ceph-dashboard/`, Prometheus 관리 화면 | AWS 공개 Gateway에서 제외하고 Bastion 터널로 접근 |

Keycloak의 공개 `/auth/` 경로에 관리 콘솔까지 무조건 노출되지 않도록 세부 라우팅을 검토한다. 서비스 내부 접근과 관리 터널 경로를 함께 마련한다. 공개 경로에서 이력서 원본 Service로 직접 연결되는 우회 경로가 없어야 한다.

공인 IP 인증서는 Let's Encrypt와 Certbot을 사용한다. 공식 안내상 IP 인증서는 짧은 유효기간을 사용하고 Certbot은 별도 설치/반영 훅이 필요하므로, **발급·갱신·Kubernetes TLS Secret 갱신·외부 반영 확인을 하나의 작업으로 구현**한다. [IP 인증서와 Certbot](https://letsencrypt.org/2026/03/11/shorter-certs-certbot.html)

갱신 기본안은 Worker 1에 고정한 `hostNetwork` CronJob이다. TCP 80은 이 작업의 HTTP-01 standalone 검증용으로 남기고 Gateway는 443을 사용한다. ACME 계정/갱신 상태는 Worker 1의 전용 영속 디렉터리에 보관하고 root 디스크 교체 시 복구할 수 있도록 별도 백업한다. `concurrencyPolicy: Forbid`, 재시도, 만료 감시, 지정 TLS Secret에 대한 제한된 갱신 권한을 구현한다. 최초 Secret 생성은 bootstrap이 담당한다. 갱신 작업이 Argo CD나 Keycloak 로그인에 의존하지 않도록 한다.

staging 발급 → 정식 발급 → 갱신 시험 → Secret 교체 → 외부 인증서 serial/만료일 변경 순서로 확인한다. 실제 주기 갱신도 운영 중 확인하며, 갱신 시험만으로 장기간 운영 검증을 완료했다고 기록하지 않는다.

AWS 내부 Pod에서 외부 issuer의 discovery/token/JWKS 접근도 별도로 검증한다. EIP를 통한 내부 재진입이 동작한다고 가정하지 않는다. 실패하면 외부 issuer를 유지하면서 지원되는 내부 backchannel/endpoint 설정을 적용한다. issuer 검사나 TLS 검증을 끄는 방식으로 통과시키지 않는다. [Keycloak hostname](https://www.keycloak.org/server/hostname)

## 6. Ceph와 데이터 이전

Worker 1에 연결한 EBS 20GiB 하나를 raw OSD로 사용한다. MON 1, MGR 1, OSD 1, pool 복제 1의 실습 구성을 유지한다. `useAllDevices`로 모든 디스크를 소비하지 않고, Terraform output의 EBS volume ID와 실제 NVMe serial/by-id 경로를 대조해 지정한다. OS 디스크·기존 서명·마운트·크기를 검사하고 불일치 시 설치를 중단한다. NVMe 장치 번호는 고정 순서라고 가정할 수 없다. [AWS EBS 장치 식별](https://docs.aws.amazon.com/ebs/latest/userguide/identify-nvme-ebs-device.html), [Rook 디스크 요구사항](https://rook.io/docs/rook/latest-release/Getting-Started/Prerequisites/prerequisites/)

AWS에는 새 CephCluster와 새 PVC를 생성한다. VM/VDI나 기존 etcd·Ceph 내부 데이터를 통째로 복사하지 않는다.

| 데이터 | 이전 방식·완료 조건 |
|---|---|
| GitOps/설정 | 검증된 Git 커밋에서 재배포, AWS 환경값만 적용 |
| 실제 이력서 HTML/PDF | 비공개 원본을 새 PVC에 적재, 원본과 SHA256 비교, 앱에는 읽기 전용 마운트 |
| Keycloak/PG | 기존 계정 유지 시 일관된 논리 백업·restore 사용, DB major/권한/사용자·realm·client와 로그인 검증 |
| Prometheus | 기존 24시간 보관 정책과 1Gi PVC 재현, AWS에서 새 수집 시작; 과거 지표 이전은 기본 범위 아님 |
| Secret·키 | AWS 환경용 생성/주입, 가져올 인증정보는 필요한 범위만 선택하고 신규 URL에 맞게 변경 |

**실행 단계 변경:** 사용자가 새 계정 구성을 선택했다. AWS에서 관리자·operator·viewer 및 OIDC 비밀값을 새로 생성하며 기존 Keycloak DB 백업과 인증 비밀값은 AWS로 전송하지 않는다. SQL 백업·원본 이력서·비밀값은 공개 Git이나 일반 검증 로그에 넣지 않는다.

AWS 검증이 끝날 때까지 로컬 VM·원본 PVC·백업은 보존한다. 전환 실패 시 AWS 공개를 중단하고 기존 로컬 환경과 백업을 기준으로 원인을 수정한다. 로컬은 기존처럼 PC 내부용이므로 AWS 공개 서비스의 자동 장애 대체처는 아니다.

Ceph 단일 OSD 장애 시 PG·이력서·Prometheus가 모두 영향을 받는다. EBS 내구성과 Ceph 복제 1을 Kubernetes 서비스 고가용성으로 표현하지 않는다. 데이터 복구를 위해 Ceph 밖에 DB 논리 백업과 이력서 원본을 보관하고 복원 시험을 남긴다. etcd 백업은 별도로 관리한다. 알려진 단일 복제 경고만 근거와 함께 허용하며 기존 로컬의 모든 `HEALTH_WARN`을 AWS에서 자동 허용하지 않는다.

## 7. 코드 변경 계획

실행 기준은 참조 채팅에서 사용한 WSL 체크아웃 `/home/yjkim/work/opensourceconsulting_interview`의 최종 정리 커밋으로 한다. 현재 Windows 폴더는 초기 AWS 초안과 로컬 사본이 섞여 있고 파일들이 Git 미추적 상태이므로 폴더 전체를 덮어쓰거나 일괄 커밋하지 않는다. AWS 작업은 기준 커밋에서 분리한 `codex/aws-kubespray` 브랜치/작업 디렉터리에서 진행한다.

| 대상 | 필요한 변경 |
|---|---|
| `infra/` | 기존 초안 검토·이관, CP/Worker 2 사양 변경, 새 AWS 환경의 PG EBS 제거, AMI 고정, 데이터 볼륨 삭제 보호 및 종료 절차 명시 |
| `kubespray/group_vars/` | 검증된 공통 설정 유지, AWS 443용 Envoy 설정을 환경별 override로 분리 |
| `inventory/aws/` — 추가 예정 | Terraform output에서 사설 IP·노드 라벨·SSH ProxyJump·API SAN 생성 |
| `scripts/render.py`, `config/` | 기존 `lab` 고정 경로를 환경별로 분리, 외부 URL·EBS ID·버전 설정 생성 |
| `playbooks/disks.yml` | AWS 신규 설치에서 PG 디스크 생성/포맷 경로 제외, Ceph 정확한 볼륨 검사 유지 |
| `vagrant/payload/platform`, `vagrant/payload/resume` | IP·포트·SSH 사용자·경로·디스크를 매개변수화하여 AWS에서도 검증된 설치 로직 사용 |
| `gitops/aws/resume/` — 추가 예정 | AWS 경로·URL·배치 설정, 별도 Argo Application으로 로컬 대상과 분리 |
| `scripts/aws-lab.sh` — 추가 예정 | 단계별 설치 및 상태/기능 검증 진입점 |
| `docs/` | AWS 실행 절차·구성도·검증 결과·비용·종료 절차, 초기 초안과의 중복 정리 |

로컬과 AWS는 kubeconfig·Terraform state·inventory·Secret·Argo Application 대상이 각각 달라야 한다. 실행 전에 계정·리전·클러스터 context·작업 경로를 출력하고 확인하도록 한다. Terraform state와 실행 plan, kubeconfig, 개인키, SQL은 Git에서 제외한다. 한 환경의 state를 Windows와 WSL에서 독립적으로 두 개 만들지 않는다.

첫 AWS 버전의 리소스 관리 주체는 현재 검증된 경계를 유지한다. Kubespray는 클러스터 기반, 설치 스크립트는 Ceph·플랫폼·모니터링, Argo CD는 이력서 앱을 담당한다. 플랫폼 전체의 GitOps 전환은 별도 후속 단계로 두어 두 도구가 같은 리소스를 동시에 수정하지 않게 한다. PVC·CephCluster에는 일반 앱의 자동 prune을 무분별하게 적용하지 않는다.

## 8. 단계별 실행과 완료 조건

다음은 **구현할 작업 순서**다. `aws-lab.sh` 등의 새 명령은 아직 존재하지 않으며 아래 표 자체를 현재 실행 가능한 절차로 해석하지 않는다.

| 단계 | 수행할 작업 | 완료 조건 |
|---|---|---|
| 0. 기준 고정 | 로컬 정리 결과 확인, 원본 커밋·버전·데이터 백업 기준 기록 | 최종 커밋 식별, 로컬 검증 결과와 미검증 범위 구분 |
| 1. AWS 환경 분리 | inventory/설정/GitOps/검증기 환경화, 이미지 아키텍처 확인 | 예시 입력 render·구문/설정 검사 성공, ARM64 누락 없음 |
| 2. 인프라 검토 | WSL 도구·AWS 인증 확인, Terraform fmt/validate/plan | 계정/리전 일치, EC2 4대·EBS 100GiB·IPv4 4개·관리 SG·예상 비용 확인 |
| 3. 서버 준비 | 검토한 plan 적용, SSH·NTP·패키지·raw 디스크 확인 | Bastion 경유 노드 접속, 사설 IP 통신, 디스크 식별 성공 |
| 4. 클러스터 | Kubespray로 K8s·Cilium·Gateway API 설치 | 3개 노드 Ready, CoreDNS/Cilium 정상, 노드 간 smoke 성공 |
| 5. 스토리지 | Rook-Ceph·RBD SC 생성, 임시 PVC 검증 | OSD up/in, PVC Bound, 쓰기/재마운트 후 데이터 일치 |
| 6. HTTPS·플랫폼 | Gateway·인증서·PG·Keycloak·Argo CD, 필요 DB restore | 외부 인증서 신뢰, issuer/callback 일치, 로그인·RBAC 정상 |
| 7. 이력서·모니터링 | 비공개 콘텐츠 적재, Argo 동기화, Prometheus·Dashboard 연결 | 파일 해시 일치, Synced/Healthy, 수집 대상 UP·그래프 데이터 존재 |
| 8. 제출 검증 | 외부망·재시작·롤백·갱신·접근 제한·PC 종료 시험 | 아래 제출 기준 통과, 증거 기록, 실패 항목 해결 |
| 9. 공개 운영 | 검증한 URL과 열람 계정 제공, 비용·만료·상태 확인 | 외부 사용 가능, 운영 중 실제 인증서 갱신 확인 |
| 10. 종료 | 백업/복원 자료 확보, 보존 자원 확정, 삭제 plan 검토·정리 | EC2·EBS·EIP·snapshot 등 잔존 및 과금 대상 확인 |

0~2단계는 EC2를 켜기 전에 끝낸다. `apply`는 별도의 실제 구축 단계다. 이번 요청의 산출물은 계획 문서이며 자원 생성·배포·데이터 이전·Git push는 수행하지 않았다.

## 9. 제출 완료 기준

- 별도 외부 네트워크에서 인증서 경고 없이 접속하고 Keycloak 로그인 → PDF 열람 → 로그아웃을 확인한다.
- 비로그인 PDF 직접 요청과 원본 Service 우회 접근을 차단하고, viewer로 Argo CD 관리 기능을 사용할 수 없음을 확인한다.
- 이력서 Pod가 `service-resume`을 사용하고 파일 수정·삭제 및 불필요한 Kubernetes API 권한이 차단된다.
- PG·이력서·Prometheus의 PVC가 모두 `rook-resume-rbd`이며 Pod 재생성 후 데이터가 유지된다.
- Ceph Dashboard는 내부 관리 경로로 접속되며 Prometheus 연동 그래프에 실제 최근 데이터가 표시된다.
- 인증서 갱신과 Secret 반영을 시험하고, PC를 꺼도 웹·로그인·수집·갱신 작업이 AWS에서 지속된다.
- Git 변경 → Argo CD 배포 → 이전 커밋 복귀를 재현한다. 콘텐츠 게시/복원은 manifest 롤백과 구분해 검증한다.
- SSH/API/DB/Ceph 관리 포트의 외부 차단과 노드 간 허용 경로를 확인한다.
- 노드 재부팅 후 고정 사설 IP·EIP·디스크 식별·서비스 복구를 확인한다. 단일 노드 중단 중에는 서비스 중단이 발생할 수 있음을 명시한다.
- 노드 메모리·OOM·Pending·디스크 사용·CPU credit, 알려진 Ceph 경고와 실제 장애 조치 기록을 남긴다.
- 구성도, 고정 버전/commit/AMI, 단계별 명령·결과, 비용, 백업·복원·종료 방법을 제출 문서로 정리한다. 비밀번호와 실제 이력서 본문은 증거 로그에서 제외한다.

## 10. 비용과 후속 확장

초기 초안의 **2주 12만 원은 이번 사양의 확정 견적이 아니다.** CP와 Worker 2 증설, PG 디스크 제거를 반영해 서울 리전의 실제 생성 시점 단가로 재산정한다. 무료 체험·계정 크레딧은 기본 비용에서 차감하지 않는다.

14일 연속 가동의 산식은 다음과 같다.

```text
EC2 = 336시간 × (t4g.small 1대 + t4g.medium 1대 + t4g.large 2대의 시간당 요금)
EBS = gp3 100GiB의 14일 비용
IPv4 = 4개 × 336시간 × $0.005 = $6.72
추가 = 외부 트래픽 + 백업/snapshot + 선택적 저장소 + 적용되는 세금
원화 환산 = 산정 시점 환율 적용
```

IPv4 단가는 [AWS VPC 요금](https://aws.amazon.com/vpc/pricing/)을 참고했다. EC2·EBS 가격과 세금·환율은 이번 작업에서 확정하지 않았으므로 총액을 제시하지 않는다. CPU credit는 초기 초안의 Standard 모드를 유지하되 설치·시연 중 고갈 여부를 검증한다. 예산을 줄일 때는 인스턴스 조기 생성 방지와 운영 기간 조정을 우선한다. EC2를 중지해도 보존 EBS·EIP 등의 비용은 남는다.

HA 요구가 추가되면 Control Plane/etcd 3대, 저장 노드 3대 이상의 Ceph 복제/실패 도메인, 다중 진입점, DB 가용성, 여러 AZ의 비용·지연을 별도로 설계한다. 현재 4대 구성을 그대로 운영용 HA라고 표현하지 않는다.

**구현 시작점은 최종 로컬 커밋 고정 → AWS 환경값 분리 → Terraform 사양·디스크 수정 → 배포 전 검증 및 새 견적 확정이다.**
