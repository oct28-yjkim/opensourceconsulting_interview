# Vagrant 1차 실습 환경 실행 가이드

1차에서 Windows PC의 VirtualBox VM으로 온프레미스 서버 구성을 재현하고, 2차에서 AWS EC2로 전환한다. 현재 실행 범위는 VM 생성, Bastion 준비, Kubespray Kubernetes 설치, Cilium Gateway, Argo CD·Keycloak·PostgreSQL, Rook-Ceph와 샘플 이력서 설치 및 HTTPS·SSO 검증이다.

`storage` 단계에서 Worker 1의 20 GiB 디스크로 Ceph OSD를 준비한다. `platform` 단계는 [웹 플랫폼 가이드](platform.md)를 따르며 PostgreSQL도 Ceph RBD PVC를 사용한다. Worker 2의 기존 5 GiB 디스크는 PG 이전 시점 복구용으로 보존한다. `resume` 단계는 [이력서·Ceph 가이드](resume.md)를 따른다. `smoke` 테스트 페이지는 인증된 이력서 서비스가 아니다.

## 기본 배치

| VM | 사설 IP | CPU | RAM | 용도 |
|---|---|---:|---:|---|
| cp1 | 192.168.56.10 | 2 | 3 GiB | Control Plane·etcd |
| worker1 | 192.168.56.11 | 2 | 8 GiB | Cilium Gateway·Argo CD·Ceph |
| worker2 | 192.168.56.12 | 2 | 6 GiB | Keycloak·PostgreSQL·이력서·RBD controller·Prometheus |
| bastion | 192.168.56.5 | 2 | 2 GiB | Ansible·Kubespray·kubectl 실행 |

합계는 4대·19 GiB이며 별도 LB VM은 만들지 않는다. 32GB PC에서 Windows와 도구에 남길 메모리를 고려한 시작 배정이다. CPU는 시분할되며 모든 VM의 vCPU 합계가 호스트 코어 수와 일치할 필요는 없다. 실제 설치·Pod 실행 시 메모리와 CPU 사용량을 확인한다.

Worker 1에는 **20GB raw 디스크**, Worker 2에는 **5GB 데이터 디스크**를 추가한다. OS 디스크는 고정 버전 Bento box의 기본 디스크를 사용하므로 AWS 설계의 OS 20GB와 같은 크기라고 가정하지 않는다. Windows 드라이브에는 box·VM·컨테이너 이미지용 여유 공간을 최소 80 GiB 이상 확보하는 것을 시작 기준으로 한다.

```mermaid
flowchart LR
    PC["Windows 브라우저<br/>127.0.0.1:18080"] --> NAT["Vagrant 포트 포워딩"]
    NAT --> GW["Worker 1<br/>Cilium Gateway :8080"]
    GW --> SVC["ClusterIP Service"]
    SVC --> POD["Worker 2 테스트 Pod"]
    PS["Windows Vagrant"] --> B["Bastion<br/>Kubespray 실행"]
    B --> CP["Control Plane"]
    B --> W["Worker 1·2"]
```

Cilium Gateway API의 host network 모드를 사용한다. `lab.interview/edge=true` 라벨이 있는 Worker 1에만 Envoy listener를 열고, Gateway의 HTTPRoute가 ClusterIP Service로 요청을 전달한다. `kubeProxyReplacement`, Gateway API CRD와 L7 proxy가 필요하며 Kubespray 설정으로 준비한다. 별도 HAProxy·MetalLB·LoadBalancer Service용 VIP는 사용하지 않는다. [Cilium host network 공식 문서](https://docs.cilium.io/en/stable/network/servicemesh/gateway-api/gateway-api/#host-network-mode)

Gateway는 공인 IP를 만들어 주지 않는다. 로컬에서는 Windows 포트 포워딩이나 host-only IP로 접근하며, AWS에서는 Worker 1의 EIP와 보안 그룹을 통해 들어온 HTTPS 요청을 같은 방식으로 전달한다. Worker 1이 중단되면 외부 접근도 중단되는 단일 진입점 구성이다.

## 작업 위치

원본 코드는 다음 WSL 저장소에서 편집한다.

```text
/home/yjkim/work/opensourceconsulting_interview
```

Vagrant와 VirtualBox는 Windows 프로그램으로 실행한다. `lab.ps1`은 필요한 파일을 아래 Windows 로컬 실행 폴더에 복사한다. 실행 상태와 VM 식별자는 이 폴더에서 한 번만 관리한다.

```text
%LOCALAPPDATA%\InterviewLab\vagrant
```

`-RuntimePath`로 다른 Windows 로컬 경로를 선택할 수 있다. 선택한 경로를 이후 명령에도 동일하게 사용해야 한다. 기존에 다른 파일이 있는 폴더에는 실행 자료를 덮어쓰지 않는다. WSL/UNC 경로 자체를 Vagrant 실행 폴더로 사용하지 않는다.

원본 수정 후 `stage`로 다시 반영한다. `cluster`는 Bastion provisioning을 다시 실행하여 최신 payload를 올린다. `.generated`의 SSH 키와 `.vagrant` 상태는 보존한다. VM을 보유한 상태에서 실행 폴더를 복제하거나 임의로 제거하지 않는다.

## Windows 사전 준비

- Windows용 **Vagrant 2.4.9 이상**.
- Vagrant가 지원하는 정식 **VirtualBox 7.2.x**.
- Windows OpenSSH Client의 `ssh-keygen`.
- BIOS/UEFI의 CPU 가상화 기능.
- box, Ubuntu 패키지, GitHub, Kubernetes/Cilium 이미지 다운로드가 가능한 네트워크.

설치 프로그램은 [Vagrant 공식 설치 페이지](https://developer.hashicorp.com/vagrant/install)와 [VirtualBox 공식 다운로드](https://www.virtualbox.org/wiki/Downloads)를 사용한다. 설치 시 드라이버 권한이나 재부팅이 필요할 수 있다. VirtualBox Extension Pack은 이 구성에 필요하지 않다.

현재 PC는 WSL2를 사용하고 Windows 하이퍼바이저가 켜져 있다. VirtualBox와 공존 시 성능 차이가 있을 수 있으므로 VM 부팅으로 확인한다. 이 프로젝트의 스크립트는 Hyper-V, WSL, 메모리 무결성 등의 Windows 설정을 자동으로 변경하지 않는다. [Vagrant WSL 안내](https://developer.hashicorp.com/vagrant/docs/other/wsl), [VirtualBox Hyper-V 공존 안내](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/AdvancedTopics.html#hyperv-support)

## 실행 순서

**Windows PowerShell**에서 실행한다. VS Code 터미널이 WSL Bash라면 별도의 Windows PowerShell 창을 사용한다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab check
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab stage
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab validate
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab up
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab cluster
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab smoke
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab storage
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab platform
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab resume
```

현재 PC에서 WSL UNC 경로의 스크립트는 기본 실행 정책으로 차단되므로 위 명령은 해당 PowerShell 프로세스에서만 실행을 허용한다. 시스템 전체 실행 정책을 변경하지 않는다.

단계별 동작은 다음과 같다.

| 명령 | 작업 |
|---|---|
| `check` | 도구 경로, VM 수·메모리, 실행 위치 표시 |
| `stage` | Windows 실행 폴더 생성, 설정 복사, 실습 전용 SSH 키 생성 |
| `validate` | stage 후 Vagrant 구성 검증, VM 생성 없음 |
| `up` | VM 생성, SSH 접근 설정, Bastion에 Ansible·Kubespray 준비 |
| `cluster` | Bastion 설정 갱신 후 Kubespray 실행, kubeconfig·kubectl 준비 |
| `smoke` | 테스트 Pod·Service·Gateway·HTTPRoute 배포 후 내부/Windows HTTP 확인 |
| `storage` | Rook·CSI·CephCluster·Pool·StorageClass 준비, Keycloak 설치 전 실행 |
| `platform` | NTP 확인 → PostgreSQL Ceph PVC → Argo CD·Keycloak·HTTPS 설치 → SSO 검증·접속 정보 내보내기 |
| `pg-ceph` | 기존 local PG 백업 → 정상 종료·파일 검증 복사 → Ceph PVC 전환·데이터·로그인 검증 |
| `resume` | Rook·CSI·Ceph·Dashboard → PVC 최초 복사 → Keycloak 이력서 로그인 → Argo CD Application → 전체 검증 |
| `monitoring` | 최소 Prometheus 설치·기존 Ceph 지표 수집·Dashboard 그래프 API 검증 |
| `resume-publish` | 기존 이력서를 백업하고 비공개 HTML·PDF를 Ceph에 게시·검증하는 명시적 관리자 작업 |
| `deploy` | validate → up → cluster → smoke 순서로 실행 |
| `status` | Vagrant VM 상태 확인 |
| `ssh` | 기본 Bastion 접속, `-Machine cp1` 등 지정 가능 |
| `halt` | VM 정상 종료, 디스크 보존 |
| `destroy` | VM 및 Vagrant 관리 디스크 삭제, Vagrant 확인 질문 표시 |

사전 준비 완료 후 한 번에 실행하려면 다음 명령을 사용한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab deploy
```

처음 실행할 때 box와 패키지를 내려받으므로 시간이 걸릴 수 있다. 다운로드·SSH·Ansible 오류가 발생하면 해당 명령이 실패 상태로 끝나며 다음 단계로 넘어가지 않는다.

## 접속 확인

`smoke` 성공 후 Windows 브라우저에서 다음 주소를 연다.

```text
http://127.0.0.1:18080/
```

화면에 `interview-lab gateway works`가 표시되어야 한다. 테스트 Pod를 Worker 2에 배치하므로 Worker 1의 Gateway에서 다른 노드의 Pod까지 연결되는지 확인한다. 테스트 Pod에는 `service-resume` ServiceAccount와 읽기 전용 ConfigMap을 사용한다. Argo CD 인증은 `platform`, 실제 이력서는 `resume` 단계에서 확인한다. 이력서는 `https://192.168.56.11:8443/`로 접속한다.

Host-only IP로는 `http://192.168.56.11:8080/`에 접근한다. 이 IP는 인터넷 공개 주소가 아니다. 포트 포워딩은 `127.0.0.1`에만 바인딩한다.

`platform` 설치 후 Argo CD는 `https://192.168.56.11:8443/argocd/`, Keycloak은 `https://192.168.56.11:8443/auth/admin/master/console/`로 접속한다. HTTPS 포워딩 `18443 → 8443`도 존재하지만, 로그인 issuer와 callback은 host-only IP로 고정했으므로 위 주소를 사용한다. 계정·인증서 안내는 [웹 플랫폼 가이드](platform.md)를 참고한다.

## Kubernetes 관리

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab ssh
```

Bastion 안에서 다음 명령을 실행한다.

```bash
~/.local/bin/kubectl get nodes -o wide
~/.local/bin/kubectl get pods -A
~/.local/bin/kubectl -n lab-smoke get gateway,httproute
```

Kubespray는 `/opt/interview/kubespray`, 가상환경은 `/opt/interview/.venv`, inventory는 `/opt/interview/inventory/hosts.json`에 둔다. kubeconfig는 Bastion의 `~/.kube/config`에 권한 `0600`으로 보관한다. 클러스터 노드들은 Vagrant NAT 주소가 아닌 `192.168.56.x` 주소로 통신하도록 inventory의 `ip`·`access_ip`를 지정한다.

## 설정 변경과 재실행

`vagrant/lab.json`에서 RAM·CPU와 호스트 포트를 변경한다. 요청은 Worker 1의 Cilium Gateway로 직접 전달한다. IP는 기본 `192.168.56.0/24` 안에서 지정한다. 기존 LAN/VPN과 이 대역이 겹치면 VM 생성 전 네트워크 설계를 변경한다. 다른 subnet을 쓰려면 Vagrantfile의 subnet 검사도 함께 변경한다.

VM 구성 변경은 실습 데이터를 보존한 후 `destroy` → 설정 수정 → `deploy` 순서로 재생성하는 것을 기본 절차로 한다. 설정만 바꾸고 이미 실행 중인 VM에 자동으로 반영되었다고 가정하지 않는다.

노드를 재생성하면 SSH 호스트 키가 바뀔 수 있다. Bastion의 `~/.ssh/known_hosts`에 충돌이 발생하면 새 VM임을 확인한 뒤 해당 IP 항목만 `ssh-keygen -R <노드IP>`로 지우고 다시 접속한다. 전체 호스트 키 검증을 끄지 않는다.

## 디스크 사용 전 확인

Worker 1과 Worker 2에서 `lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS`로 추가 디스크를 확인한다. `up`·`cluster`·`smoke`는 포맷하지 않는다. `platform`은 Ceph PVC를 사용하며 Worker 2의 기존 PG 디스크를 포맷하거나 연결하지 않는다. `storage`와 `resume`은 Worker 1의 빈 전용 디스크만 확인하여 Rook이 BlueStore로 사용하게 한다. 재실행에서는 기록된 by-id·serial과 기존 Ceph 서명을 검사하며 데이터를 지우지 않는다. `/dev/sdb`처럼 순서만으로 디스크를 선택하지 않는다. [PG 이전·원본 보존](postgres-ceph.md)을 참고한다.

Vagrant의 디스크 기능은 VirtualBox에서 별도 디스크를 생성·연결하며 디스크 변경에는 VM 재시작이 필요할 수 있다. [Vagrant 디스크 공식 문서](https://developer.hashicorp.com/vagrant/docs/disks/virtualbox)

## 2차 AWS로 옮길 때

| 재사용 | 환경별로 변경 |
|---|---|
| `kubespray/group_vars/k8s_cluster.yml`의 CNI·Kubernetes 기본 설정 | 서버 생성: Vagrant → Terraform |
| Kubespray 설치 방식과 역할 구분 | inventory IP·SSH 사용자·키·접속 경로 |
| Gateway와 HTTPRoute 개념 | host-only/localhost 포워딩 → EIP·보안 그룹 |
| Argo CD·인증·이력서의 선언형 설정 | x86_64 로컬 이미지 → ARM64 지원 이미지 확인 |
| 파일·DB 데이터의 용도 분리 | VDI 디스크 → EBS 장치 식별과 연결 |

AWS에서는 외부 HTTPS 443과 인증서 갱신을 구성한다. 로컬의 비특권 Gateway 포트 8080·8443을 443으로 바꾸면 Envoy의 포트 바인딩 capability도 맞춰야 한다. 로컬 Vagrant 상태와 AWS Terraform 상태는 별도로 관리한다. 공통 설정을 재사용한다는 것은 두 환경의 모든 주소·디스크·인증서가 같다는 의미가 아니다.

## 버전과 현재 검증 범위

Bento Ubuntu 24.04 box `202510.26.0`, Kubespray `v2.32.0`의 고정 commit을 사용한다. Kubernetes `1.36.4`, Cilium `1.20.2`, Gateway API `1.6.2`는 해당 Kubespray 릴리스에 맞춘다. Kubespray의 requirements로 Bastion 전용 Ansible 가상환경을 구성한다. [Kubespray 릴리스](https://github.com/kubernetes-sigs/kubespray/releases/tag/v2.32.0), [Bento box](https://portal.cloud.hashicorp.com/vagrant/discover/bento/ubuntu-24.04)

실제 VM 부팅과 클러스터 설치 완료는 `up`·`cluster`·`smoke` 단계의 성공 또는 전체 단계를 실행하는 `deploy` 성공으로 판정한다. 파일 구문 검사나 inventory 생성 성공만으로 설치 완료로 간주하지 않는다.

2026년 12월 4일 준비 단계에서 확인한 결과:

- WSL 원본에서 Windows 실행 폴더로 `stage` 성공, 전용 SSH 키 생성.
- Windows Vagrant 2.4.9와 VirtualBox 7.2.22 설치 완료. 실제 VirtualBox provider를 포함한 `validate` 통과.
- PowerShell 파서와 모든 Bash 스크립트의 구문 검사 통과.
- Ansible 2.19 계열의 inventory 로딩과 공통 group_vars 병합 확인.
- 네트워크 대역·노드 역할·메모리·데이터 디스크·Gateway 경로·SSH 설정 검사 5개 통과.
- Bastion VM 생성·부팅·SSH 연결 및 `192.168.56.5` 네트워크 설정 확인. 현재 Bastion은 실행 중이다.
- Bastion에 Ansible 12.3.0, ansible-core 2.19.15, Kubespray v2.32.0 설치 완료. 실제 Bastion에서 전체 클러스터 플레이북의 `--syntax-check` 통과.
- `vagrant up --provider=virtualbox --no-parallel` 정상 종료. Bastion·Control Plane·Worker 2대 모두 실행 중이며 전체 VM 메모리 배정은 19 GiB다.
- Bastion에서 `cp1`, `worker1`, `worker2` 모두 Ansible `ping` 성공. 각 노드의 `192.168.56.10`, `.11`, `.12` 주소를 확인했다.
- Worker 1의 Ceph용 20 GiB 디스크와 Worker 2의 기존 PG용 5 GiB 디스크가 연결되어 있다. 최초 `platform`에서 Worker 2 디스크를 ext4로 마운트했다. 2026-12-05 PG를 Ceph RBD 4Gi로 이전한 뒤 기존 디스크는 복구용으로 보존한다.
- Worker 2는 첫 부팅에서 SSH 응답이 지연되어 해당 VM만 CLI로 재부팅한 뒤 정상 프로비저닝했다. 정확한 초기 지연 원인은 확인하지 않았다.
- Kubernetes `v1.36.4`, containerd `2.3.5`, Cilium `1.20.2` 설치 완료. `cp1`, `worker1`, `worker2` 모두 `Ready`다.
- Cilium·Envoy DaemonSet 각각 3/3, Cilium Operator 1/1, CoreDNS 2/2, metrics-server 1/1 준비 완료. `cilium-dbg status --brief`는 `OK`다.
- HAProxy VM 옵션과 설치 파일을 제거했다. Gateway `lab-smoke/local`은 `gatewayClassName: cilium`, 주소 `192.168.56.11`, `Programmed=True`다.
- `smoke` 정상 종료. Windows의 `http://127.0.0.1:18080/` → Worker 1 Cilium Gateway → Service → Worker 2 테스트 Pod 경로에서 `interview-lab gateway works` 응답을 확인했다.
- HTTPS, Argo CD 3.6.4, Keycloak 26.8.2, PostgreSQL 17.12 설치 완료. Keycloak SSO와 DB 재시작 후 계정 유지를 확인했다. 상세 검증 범위는 [웹 플랫폼 가이드](platform.md)에 기록한다.
- VM 시간 차이로 발생한 OIDC 토큰 만료 오류를 NTP로 해결했다. 네 VM의 초기 provisioning과 `platform` 단계에서 시간 동기화를 설정·확인한다.
- 2026-12-05 Rook-Ceph·Ceph Dashboard와 샘플 이력서 배포 완료. `service-resume`, Keycloak 로그인, 읽기 전용 Ceph PVC, Argo CD GitOps와 Pod 재시작 후 파일 보존을 확인했다. 상세 결과와 실습용 Ceph 경고는 [이력서 가이드](resume.md)에 기록한다.

이번 실제 설치에서는 Cilium에 필요한 `kube_owner: root`를 추가하고, Ansible의 `become: false` 로컬 작업까지 sudo를 강제하던 inventory의 `ansible_become` 값을 제거했다. 원격 노드의 관리자 작업은 playbook의 `--become`으로 수행한다. SSH 호스트 키는 Bastion의 `~/.ssh/known_hosts`에 보관하도록 명시했다.

Control Plane 초기화 후 중단된 설치를 재개하면서 CNI가 없어 `NotReady`인 노드를 먼저 기다리는 상황이 있었다. API 서버와 etcd 정상 기동 및 이미지 준비 완료를 확인한 뒤, Bastion에서 `bash /opt/interview/cluster.sh --skip-tags control-plane,download`로 남은 단계를 완료했다. 이는 이번 부분 설치의 복구에 사용한 명령이며, 새 환경은 기본 `cluster` 또는 `deploy`로 전체 단계를 실행한다. 이번 검증은 단계별 실행과 복구 후 `smoke` 성공 기준이며, 새 VM에서 단일 `deploy` 명령을 다시 실행한 검증은 하지 않았다.

VM은 Windows에 설치한 VirtualBox에 등록된다. Ubuntu/WSL에서 실행한 VirtualBox 관리자는 별도 목록을 사용하므로 Windows VM이 표시되지 않을 수 있다. GUI 없이 PowerShell에서 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab status`로 확인하고, 사용을 마치면 같은 명령의 `status`를 `halt`로 바꾸어 VM을 종료한다. `$lab`은 위의 WSL 프로젝트 내 스크립트 경로다.
