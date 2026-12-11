# Vagrant 설치와 운영

PC의 VirtualBox에 VM 4대를 만듭니다. 명령은 **WSL Ubuntu의 저장소 루트**에서 실행합니다. 소스는 Linux 파일시스템(`~/work/…`)에, VM 실행 상태는 Windows 폴더에 둡니다.

## 1. 실행 환경 준비

Windows에는 VirtualBox와 Vagrant 2.4.9가 필요합니다. WSL에는 `git`, `curl`, `unzip`, `python3-venv`가 필요합니다.

```bash
sudo apt-get update
sudo apt-get install -y git curl unzip python3-venv
./scripts/lab.sh vagrant prepare
```

자동 처리: 고정 버전 도구와 Python 패키지를 `.tools`·`.venv`에 준비하고 Linux Vagrant를 설치합니다. Windows와 Linux Vagrant 버전이 다르면 중단합니다. Windows VirtualBox는 그대로 사용합니다.

## 2. VM 생성 또는 시작

`environments/vagrant/lab.json`에서 CPU·메모리·IP를 확인합니다. 기본값은 총 8 vCPU·19 GiB RAM입니다.

```bash
./scripts/lab.sh vagrant up
./scripts/lab.sh vagrant status
```

자동 처리:

1. 공통 bootstrap과 Vagrant 설정을 실행 폴더에 복사합니다.
2. 기존 `.vagrant` VM 식별자·SSH 키·디스크를 재사용합니다. 새 환경에서만 VM을 만듭니다.
3. 노드 시간·SSH·패키지를 준비하고, Bastion에 Kubespray와 Python 환경을 설치합니다.
4. WSL에서는 부팅 멈춤을 피하기 위해 1 vCPU로 부팅한 뒤 나머지 CPU를 연결합니다. 재시작도 `up`을 사용합니다.

완료 기준: `cp1`, `worker1`, `worker2`, `bastion`이 모두 `running`. 새 설치에서는 아직 Kubernetes와 앱을 설치하지 않은 상태입니다.

WSL 기본 실행 폴더는 `C:\Users\사용자\AppData\Local\InterviewLab\vagrant`입니다. 변경할 때는 `LAB_VAGRANT_RUNTIME`을 지정합니다. 기존 환경에서 다른 빈 경로를 지정하면 새 VM 환경이 되므로 기존 경로를 유지합니다.

## 3. Kubernetes 설치

```bash
./scripts/lab.sh vagrant cluster
```

자동 처리: 소스 전달 → `lab.json`에서 hosts 생성 → 공통/환경 inventory 합성 → SSH 점검 → Kubespray `cluster.yml` → Bastion kubeconfig·kubectl 준비. Cilium Gateway API도 이 단계에 설치됩니다.

완료 기준: Kubernetes 노드 3대가 `Ready`. Bastion은 Kubernetes 노드에 포함되지 않습니다.

## 4. Argo CD와 서비스 배포

```bash
./scripts/lab.sh vagrant bootstrap
./scripts/lab.sh vagrant trust-ca
```

`bootstrap`은 전용 Ceph 디스크와 기존 PVC를 확인하고, Secret·로컬 CA·TLS·Argo CD를 준비합니다. 이어 Argo CD가 `lab`의 순서에 따라 **platform → resume**을 배포하고 로그인·권한·모니터링을 검사합니다. 새 설치는 계정을 생성하며 재실행은 기존 계정을 재사용합니다.

빈 콘텐츠 볼륨에는 샘플 이력서로 초기 화면을 만듭니다. 기존 파일은 일반 GitOps Sync로 교체하지 않습니다.

`trust-ca`는 생성한 공개 CA 인증서를 Windows 현재 사용자 인증서 저장소에 등록합니다. 개인키는 등록하지 않습니다. Windows가 보안 경고를 표시하면 인증서 이름 `Interview Vagrant Local CA`를 확인하고 승인합니다.

| 화면 | 기본 주소 |
|---|---|
| 이력서 | https://192.168.57.100/ |
| Argo CD | https://192.168.57.100/argocd/ |
| Keycloak 관리 | https://192.168.57.100/auth/admin/master/console/ |
| Ceph Dashboard | https://192.168.57.100/ceph-dashboard/ |

`bootstrap`이 받은 계정 정보는 `.local/vagrant/access/web-access.json`에 있습니다. 다시 받으려면 `./scripts/lab.sh vagrant access`를 실행합니다. 비밀번호는 Git에 넣지 않습니다.

## 5. 이력서 게시와 점검

```bash
mkdir -p .local/vagrant/resume-content
# 이 폴더에 index.html, 필요하면 resume.pdf를 복사한다.
./scripts/lab.sh vagrant publish
./scripts/lab.sh vagrant check --deep
```

`publish`는 기존 HTML·PDF를 Bastion에 백업하고 Ceph PVC의 파일을 교체합니다. HTML은 필수이고 PDF는 선택입니다. `check --deep`은 임시 검사 Job으로 로그인·권한·그래프를 확인합니다.

## 중단·재개와 오류 확인

```bash
./scripts/lab.sh vagrant halt          # 정상 종료
./scripts/lab.sh vagrant up            # 기존 VM 다시 시작
./scripts/lab.sh vagrant check
./scripts/lab.sh vagrant ssh bastion   # Bastion에서 kubectl 사용
```

설치 실패 시 실패한 단계의 로그와 상태를 확인한 뒤 다시 실행합니다. 디스크 식별자나 PVC가 다르다는 오류는 데이터와 설정을 먼저 확인합니다. Bash 명령별 처리와 수정 반영 방법은 [실행 흐름](code-reading.md)에 있습니다.

## 백업 후 새로 만들기

재생성하면 기존 VM과 Ceph 데이터가 삭제됩니다. 실제 이력서와 Bastion의 비공개 web state, PostgreSQL dump를 PC에 백업하고 복원 가능 여부를 먼저 확인합니다. 백업을 확인한 뒤 다음 순서로 실행합니다.

```bash
./scripts/lab.sh vagrant destroy --confirm-lab
```

삭제 후 2~5단계를 다시 실행합니다. 새 비밀번호를 확인하고, 보관한 실제 이력서를 `publish`로 게시합니다. 이전 DB와 계정은 자동 복원하지 않습니다.

## 서비스 LoadBalancer 네트워크

VM의 기본 NAT NIC는 외부 다운로드, `eth1`의 `192.168.56.0/24`는 노드·관리 통신에 사용합니다. Worker 두 대만 `eth2`를 추가해 `192.168.57.0/24` 서비스망에 연결합니다. PC의 해당 Host-only 어댑터는 `.57.1`, Worker의 NIC는 `.57.11`/`.57.12`이며 VIP 풀 `.57.100–119`와 겹치지 않습니다. 서비스망 DHCP는 사용하지 않습니다.

Cilium LB IPAM이 Gateway의 LoadBalancer Service에 `.57.100`을 할당하고 L2 Announcement가 `eth2`에서 ARP에 응답합니다. Gateway는 hostNetwork를 사용하지 않으며 `externalTrafficPolicy: Cluster`, `allocateLoadBalancerNodePorts: false`입니다. VIP당 한 Worker가 유입을 받고 Envoy가 TLS를 종료해 HTTPRoute의 백엔드 Pod로 전달합니다.

`service-network.sh`의 전용 nftables netdev 테이블은 서비스 NIC에서 ARP와 VIP:443만 허용합니다. 노드 NIC의 기존 8443/NodePort 접근도 제한합니다. Cilium의 `loadBalancerSourceRanges`는 서비스망과 클러스터 내부 Pod·노드만 허용하여, 노드망의 PC/Bastion에서 VIP로 우회하는 접속도 제한합니다. Kubernetes가 관리하는 방화벽 테이블은 수정하거나 초기화하지 않습니다.

Bastion에는 서비스 NIC를 붙이지 않습니다. bootstrap/check는 실행 시간 동안만 localhost CONNECT 프록시와 Worker 경유 SSH 터널을 사용해 VIP를 검증합니다. 브라우저·tcpdump 검증은 PC에서 서비스망으로 직접 요청하며 이 관리용 터널을 거치지 않습니다.

기존 VM 전환은 DB·이력서·인증정보를 검증 백업한 후 진행합니다. `reload worker1 worker2`는 디스크를 재생성하지 않고 서비스 NIC와 정책을 적용합니다. 이후 `cluster`로 Cilium 설정을 반영하고 `bootstrap`으로 GitOps 리소스를 적용합니다. GatewayClass 변경 시 기존 Gateway 리소스의 일회성 재생성이 필요할 수 있으나 PVC는 삭제하지 않습니다. VIP 변경에 따른 서버 인증서는 기존 CA로 재발급하며 비밀번호는 유지합니다.

```bash
./scripts/lab.sh vagrant reload worker1 worker2
./scripts/lab.sh vagrant cluster
./scripts/lab.sh vagrant bootstrap
./scripts/lab.sh vagrant check --deep
```

Windows/Hyper-V 환경에서는 1 CPU로 부팅한 후 CPU를 연결합니다. 기존 클러스터의 kubelet은 CPU 연결 후 재시작해 용량을 다시 읽도록 합니다.

로컬 접속의 클라이언트는 Windows PC입니다. Windows Host-only 어댑터 `192.168.57.1/24`와 워커의 `eth2`가 같은 가상 스위치에 연결되며, 브라우저 주소는 `https://192.168.57.100`입니다. 공유기 포트 포워딩 없이 Windows에서 직접 접속합니다. 새 Host-only 어댑터 생성 시 Windows UAC 승인이 필요할 수 있습니다.

기존 클러스터에서 Cilium 설정만 다시 적용할 때는 `./scripts/lab.sh vagrant cluster --tags download,cilium,node-label`을 사용할 수 있습니다. 재부팅으로 `/tmp/releases`가 지워질 수 있으므로 `download` 태그도 포함합니다.
