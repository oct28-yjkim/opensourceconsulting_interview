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

`service-network.sh`의 전용 nftables netdev 테이블은 서비스 NIC에서 ARP와 VIP:443 요청을 허용하고, 워커가 VIP에 접속할 때 필요한 HTTPS 응답도 해당 서비스 NIC 주소의 임시 포트로만 허용합니다. 노드 NIC로 들어오는 VIP 패킷과 기존 8443/NodePort 접근은 차단합니다. Cilium의 `loadBalancerSourceRanges`는 서비스망과 클러스터 내부 Pod·노드만 허용하여, 노드망의 PC/Bastion에서 VIP로 우회하는 접속도 제한합니다. Kubernetes가 관리하는 방화벽 테이블은 수정하거나 초기화하지 않습니다.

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
## L2 광고와 실제 패킷 확인

설정은 [Cilium inventory](../environments/vagrant/inventory/group_vars/k8s_cluster.yml), [VIP 값](../environments/vagrant/values.yaml), [GitOps LB 리소스](../gitops/platform/templates/loadbalancer.yaml)에 있습니다.

1. `CiliumLoadBalancerIPPool`은 `lab.interview/service-lb=true` Service에 `.57.100–119`에서 주소를 할당합니다. Gateway는 `.57.100`을 요청합니다.
2. `CiliumL2AnnouncementPolicy`는 `lab.interview/lb-advertiser=true` 워커를 후보로 삼고 `^eth2$`에서 LoadBalancer IP만 광고합니다.
3. Cilium agent가 Service별 Kubernetes Lease를 획득합니다. 해당 워커만 “VIP의 MAC은 내 eth2 MAC”이라고 ARP에 응답합니다. VIP를 NIC의 일반 IP로 직접 추가하지 않습니다.
4. PC가 그 MAC으로 VIP:443 패킷을 보내면 Cilium이 Envoy로 전달합니다. Envoy가 TLS를 종료하고 HTTPRoute에 따라 Pod로 전달합니다. 다른 워커의 Pod이면 `eth1` 노드망에서 VXLAN UDP 8472를 사용합니다.

VIP별 유입 담당은 한 대이며, 두 워커가 동시에 같은 VIP의 트래픽을 나눠 받는 구조는 아닙니다. 광고 담당이 바뀌면 새 워커가 Gratuitous ARP로 이웃의 MAC 정보를 갱신합니다. 이 구성은 워커의 NIC·서브넷을 분리한 것이며 전용 LB VM을 추가한 구성은 아닙니다. Host-only 서비스망은 Windows 호스트에서 직접 접근하며 공유기 너머 다른 PC에 자동으로 광고되지 않습니다.

Bastion에서 광고 담당과 Service를 확인합니다.

```bash
kubectl -n kube-system get lease cilium-l2announce-platform-gateway-cilium-gateway-platform
kubectl get ciliuml2announcementpolicy interview-service -o yaml
kubectl -n platform-gateway get svc cilium-gateway-platform -o wide
```

광고 담당 워커에서 캡처를 실행하고, 별도 Windows PowerShell에서 아래 요청을 실행합니다.

```bash
sudo timeout 30 tcpdump -nnei eth2 'arp or (host 192.168.57.100 and tcp port 443)'
# 다른 워커의 Pod로 전달되는 요청이면 노드 NIC에서도 확인한다.
sudo timeout 30 tcpdump -nnei eth1 'udp port 8472'
```

```powershell
curl.exe --noproxy '*' --ssl-revoke-best-effort -o NUL -w '%{http_code}' https://192.168.57.100/argocd/
Get-NetNeighbor -IPAddress 192.168.57.100
```

`--ssl-revoke-best-effort`는 로컬 CA에 CRL이 없을 때 Windows curl의 조회 실패를 허용하며 CA 신뢰와 IP 인증서 검증은 유지합니다. 브라우저는 앞 단계의 `trust-ca` 등록 후 같은 URL을 사용합니다. ARP 캐시가 이미 있으면 매 요청마다 ARP가 보이지 않으므로 TCP 패킷의 목적지 MAC도 확인합니다.

2026-12-11 실제 검증에서는 임시 테스트 Pod를 각 워커에 고정하고 Windows에서 두 백엔드 모두 HTTPS 200을 확인했습니다. 다음은 tcpdump 필드 발췌이며 시간은 UTC입니다.

```text
05:21:32.536941 ARP Request who-has 192.168.57.100 tell 192.168.57.1
05:21:32.537001 ARP Reply 192.168.57.100 is-at 08:00:27:7b:9a:5a
05:26:27.913746 192.168.57.1:55318 -> 192.168.57.100:443  SYN
05:26:27.914013 192.168.57.100:443 -> 192.168.57.1:55318  SYN,ACK
05:26:28.143564 outer 192.168.56.11 -> 192.168.56.12 UDP 8472
                 inner 10.234.1.8:41261 -> 10.234.2.45:8080 GET /network-trace-worker2?sample=0
05:26:28.148538 10.234.2.45:8080 -> 10.234.1.8:41261 HTTP/1.0 200 OK
```

당시 worker1의 서비스 MAC은 `08:00:27:7b:9a:5a`, Cilium ingress IP는 `10.234.1.8`, worker2의 테스트 Pod IP는 `10.234.2.45`였습니다. TLS가 종료된 뒤 Pod로 가는 연결은 별도 TCP 연결이므로 Pod 캡처의 출발지 IP가 PC IP와 다릅니다.

worker1의 광고 후보 라벨을 잠시 제외하는 전환 검사에서는 2.21초 후 Lease가 worker2로 넘어갔습니다. `05:35:23.181538` worker2 MAC `08:00:27:2a:30:46`의 Gratuitous ARP를 확인했고, `05:35:24.751652` Windows의 새 TCP SYN 목적지가 그 MAC으로 바뀌었습니다. HTTPS 응답도 성공한 뒤 후보 라벨을 복구했습니다. 이는 **광고 자격을 철회한 전환 검사**이며 VM 장애 복구 시간이나 기존 TCP 세션 유지 시간을 보장하는 수치는 아닙니다.

원본 pcap·응답·전환 결과는 실행 PC의 `.local/vagrant/lb-migration/`에 보관합니다. 임시 검사 Namespace는 확인 후 삭제하며 기존 이력서·인증정보는 캡처나 공개 Git에 넣지 않습니다.

### 기존 hostNetwork 환경 전환 시 확인

Cilium 설정 변경 시 agent와 operator가 실제로 재시작되어야 하므로 `rollOutCiliumPods`와 `operator.rollOutPods`를 켭니다. 노드망 선택 값은 Helm의 `nodePort.directRoutingDevice: eth1`입니다.

기존 hostNetwork Gateway에서 전환한 경우에만 파생 Service에 `service.cilium.io/node-selector: lab.interview/edge=true`가 남거나, 파생 CiliumEnvoyConfig에 이전 443 listener가 남을 수 있습니다. Cilium의 새 모드와 Gateway의 `interview-service` class 적용을 먼저 확인한 뒤 잔여 항목이 있을 때 다음 복구를 수행합니다. Controller가 파생 설정을 다시 만들며 PVC·Secret은 삭제하지 않습니다.

```bash
kubectl -n platform-gateway annotate svc cilium-gateway-platform service.cilium.io/node-selector-
kubectl -n platform-gateway delete ciliumenvoyconfig cilium-gateway-platform
```

이후 두 워커의 Cilium BPF Service 목록에 VIP가 있고 Gateway가 `Programmed=True`인지 확인한 뒤 `check --deep`을 실행합니다. 신규 설치에는 이 잔여 설정 제거가 필요하지 않습니다.
