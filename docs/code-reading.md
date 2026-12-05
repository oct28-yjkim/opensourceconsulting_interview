# 코드 읽기

먼저 브라우저 요청 하나를 따라간다. **Gateway → 로그인 프록시 → Nginx → Ceph 파일** 순서다. 로그인 프록시는 Keycloak에 사용자를 확인하고, Keycloak은 PG에 계정을 저장한다. Argo CD는 웹 요청을 처리하지 않고 Git의 YAML을 Kubernetes에 적용한다.

## 1. VM부터 확인하기

[lab.json](../vagrant/lab.json)은 VM 사양표다. `name`은 VM 이름 접두사, `box`·`box_version`은 OS 이미지, `kubespray_tag`·`kubespray_commit`은 설치 도구 버전이다. `nodes`의 `ip`, `cpus`, `memory_mb`는 각 VM의 주소·CPU·메모리다. `data_disk_gb`는 OS와 별도의 디스크이며 `data_disk_name`과 함께 기존 디스크를 식별하므로 함부로 바꾸지 않는다. `host_https_port`는 Windows localhost의 보조 접속 포트다. 로그인에는 README의 기본 주소를 사용한다.

[Vagrantfile](../vagrant/Vagrantfile)은 위 사양을 읽어 VM을 만든다. `nodes.each` 아래가 **VM 한 대에 반복할 작업**이다. `private_network`는 PC와 VM 사이 주소, `forwarded_port`는 Windows 포트와 VM 포트 연결이다. `provision`은 VM 생성 후 파일 복사나 명령 실행이다. Bastion에만 Kubespray와 설치 소스를 넣는다.

[lab.ps1](../vagrant/lab.ps1)은 Windows 실행 창구다. 맨 위 `param`은 받을 명령, `Stage-Lab`은 소스·키 준비, `Invoke-Vagrant`는 Vagrant 실행, 맨 아래 `$commands`는 실제로 실행할 설치 파일 표다. VM 상태는 `%LOCALAPPDATA%\InterviewLab\vagrant`에 남는다. WSL의 소스 폴더와 이 실행 폴더는 용도가 다르다.

## 2. Kubernetes 설정 읽기

[k8s_cluster.yml](../kubespray/group_vars/k8s_cluster.yml)의 위쪽은 Kubernetes 버전·Pod/Service IP 대역·DNS·부가 도구다. 아래쪽은 Cilium이다. `kube_proxy_remove`와 `cilium_kube_proxy_replacement`는 Service 처리를 Cilium이 맡도록 한다. `gatewayAPI.hostNetwork`는 Gateway가 노드 포트에 직접 수신하도록 하며 `lab.interview/edge` 라벨을 가진 worker1로 한정한다.

[render-inventory.py](../vagrant/payload/render-inventory.py)는 같은 VM 주소를 Ansible 접속 목록으로 변환한다. `kube_control_plane`과 `etcd`에는 cp1, `kube_node`에는 worker1·worker2를 넣는다. [cluster.sh](../vagrant/payload/cluster.sh)는 이 목록을 가지고 Kubespray의 `cluster.yml`을 실행한다.

## 3. YAML 한 줄씩 읽는 공통 규칙

| 표현 | 의미 |
|---|---|
| `---` | 다음 Kubernetes 리소스 시작 |
| `apiVersion`, `kind` | 사용할 API와 만들 리소스 종류 |
| `metadata.name`, `namespace` | 이름과 소속 공간 |
| `spec` | 만들고 싶은 상태. 실제 결과는 `kubectl get`의 status로 확인 |
| `{name: x, port: 80}` | 들여쓰기 대신 한 줄에 적은 YAML 사전 |
| `labels`, `selector` | 대상에 붙인 이름표와 그 이름표로 대상을 고르는 조건 |
| `replicas`, `image` | 실행할 Pod 수와 컨테이너 이미지 |
| `requests`, `limits` | 배치에 필요한 자원량과 사용 상한. `100m` CPU는 0.1코어 |
| `readinessProbe`, `livenessProbe` | 요청을 받을 준비 여부, 재시작이 필요한지 확인 |
| `secretKeyRef` | 비밀번호를 코드에 쓰지 않고 Secret에서 읽음 |
| `volumes`, `volumeMounts` | 연결할 저장소와 컨테이너 안의 연결 경로 |
| `readOnly`, `runAsNonRoot` | 해당 마운트 쓰기 금지, root 사용자 실행 금지 |
| `__이름__` | 설치 Python 코드가 실제 값으로 바꾸는 자리 |

리소스별로 맨 위 주석을 먼저 읽고 `metadata → spec`을 따라간다. `Deployment`는 앱 실행, `Service`는 앱의 내부 주소, `PVC`는 저장소 요청, `NetworkPolicy`는 통신 허용 조건이다. `Gateway`는 입구, `HTTPRoute`는 URL별 목적지다.

## 4. 이력서 요청을 코드에서 따라가기

[gitops/vagrant/resume/resources.yaml](../gitops/vagrant/resume/resources.yaml) 안에서 다음 이름을 검색한다.

1. **HTTPRoute `resume`**: `/` 요청을 `resume-auth:4180`으로 보낸다.
2. **Deployment `resume-auth`**: `oidc-issuer-url`에서 Keycloak을 찾고 `allowed-group`으로 열람 자격을 확인한다. `redirect-url`은 로그인 결과를 돌려받는 주소다. 인증 성공 시 `upstream`인 Nginx로 요청을 보낸다.
3. **Service / Deployment `resume-web`**: Service가 같은 `app` 라벨의 Pod로 연결한다. Nginx 설정은 `resume-nginx` ConfigMap에 있다.
4. **PVC `resume-content`**: `rook-resume-rbd`로 요청한 디스크다. Nginx는 `/usr/share/nginx/html`에 읽기 전용으로 연결한다.
5. **NetworkPolicy `resume-only-auth`**: 로그인 프록시를 거치지 않은 Nginx 접근을 막는다.

`service-resume`은 이 구현에서 **Nginx Pod의 Kubernetes ServiceAccount 이름**이다. `serviceAccountName: service-resume`으로 연결한다. 웹사이트 로그인 사용자 `viewer`와는 다른 계정이다. Kubernetes API 접근 토큰도 자동 마운트하지 않는다.

## 5. Python 설치 코드 읽기

파일 끝의 `if __name__ == '__main__'`이 직접 실행했을 때의 시작점이다. 그 위 `main()` 또는 `install()`을 먼저 읽고 호출하는 함수를 따라간다. 함수 바로 위 주석에 목적을 적었다.

`p`는 [platform/install.py](../vagrant/payload/platform/install.py)를 불러온 이름이다. `p.kubectl(...)`은 터미널 명령, `p.apply({...})`는 사전을 YAML로 바꿔 적용, `p.http(...)`는 Keycloak 관리 API 호출이다. `assert`와 `raise`는 잘못된 디스크·비밀번호·상태에서 진행을 멈춘다. `wait_json`은 실제 상태를 읽으며 준비 완료를 기다린다.

| 설치 파일 | 함수 실행 흐름 |
|---|---|
| `platform/install.py` | Ceph 확인 → 비밀번호 재사용/생성 → 인증서 → PG·Keycloak·Gateway → Argo CD → Keycloak 계정·OIDC 연결 |
| `resume/storage.py` | 디스크 확인 → Rook·CSI 공식 차트 → Ceph·풀·StorageClass → 준비 대기 |
| `resume/install.py` | 로그인 키 → Keycloak 열람 그룹 → PVC·파일 → Argo CD Application → 접속 정보 |
| `resume/publish.py` | 로컬 파일 확인 → 임시 쓰기 Pod → 기존 파일 백업(교체 시) → 해시 확인·파일 이동 → Pod 정리 |
| `resume/monitoring.py` | Prometheus 설정 적용 → 준비 대기 → 설정 검사 → Ceph Dashboard의 Prometheus URL 연결 |

파일 복사에서 `sha256`은 전송 전후 내용이 같은지 비교한다. 인증서 생성의 개인키와 로그인용 Secret은 비공개 상태 폴더에 보관한다. 비밀번호는 재실행 때 새로 만들지 않는다. OIDC의 `clientId`는 로그인 대상 앱의 이름, `redirectUris`는 로그인 결과를 받을 허용 주소, `groups`는 앱 권한 판단에 넘기는 그룹 정보다.

## 남겨 둔 파일과 필요한 이유

같은 기능의 이력·보고서는 두지 않는다. 아래 파일들은 실행 입력, 설치 동작, 실제 앱 선언 또는 그 설명이다.

| 파일 | 필요한 이유 |
|---|---|
| [README.md](../README.md) | 구조·설치·접속·점검·종료 절차 |
| [docs/code-reading.md](code-reading.md) | 이 읽기 안내와 파일 목록 |
| [docs/resume-presentation.md](resume-presentation.md) | 면접 제출용 구성도·URL·계정·구축의견 및 환경 비교 |
| [.gitignore](../.gitignore) | 실제 이력서·키·VM 데이터가 Git에 들어가지 않게 제외 |
| [.gitattributes](../.gitattributes) | Windows/Linux 줄바꿈 차이로 스크립트가 깨지는 것 방지 |
| [apps/resume/index.html](../apps/resume/index.html) | 새 설치에서 보여줄 공개 샘플 |
| [kubespray/group_vars/k8s_cluster.yml](../kubespray/group_vars/k8s_cluster.yml) | Kubernetes·Cilium 설치 옵션 |
| [vagrant/lab.json](../vagrant/lab.json) | VM 사양·주소·Kubespray 버전의 기준 |
| [vagrant/Vagrantfile](../vagrant/Vagrantfile) | VM·네트워크·디스크·초기 작업 정의 |
| [vagrant/lab.ps1](../vagrant/lab.ps1) | Windows의 단일 실행 창구 |
| [scripts/common.sh](../vagrant/scripts/common.sh) | 모든 VM의 기본 패키지·SSH 공개키 등록 |
| [scripts/bastion.sh](../vagrant/scripts/bastion.sh) | Bastion 전용 패키지·개인키 준비 |
| [scripts/refresh-payload.sh](../vagrant/scripts/refresh-payload.sh) | 복사된 소스를 `/opt/interview`에 배치 |
| [payload/setup-kubespray.sh](../vagrant/payload/setup-kubespray.sh) | 고정 버전 Kubespray·Python 환경 준비 |
| [payload/render-inventory.py](../vagrant/payload/render-inventory.py) | VM 사양을 Ansible 접속 목록으로 변환 |
| [payload/cluster.sh](../vagrant/payload/cluster.sh) | Kubespray 실행과 kubectl 준비 |
| [payload/time-sync.sh](../vagrant/payload/time-sync.sh) | VM 시간 오차로 TLS·로그인 토큰이 실패하는 것 방지 |
| [payload/platform.sh](../vagrant/payload/platform.sh) | 노드 시간을 맞춘 뒤 플랫폼 설치 실행 |
| [payload/check.sh](../vagrant/payload/check.sh) | 현재 상태를 보여주는 kubectl 명령 모음 |
| [platform/config.yaml](../vagrant/payload/platform/config.yaml) | 이미지·Argo CD 버전·저장소·인증 영역 |
| [platform/resources.yaml](../vagrant/payload/platform/resources.yaml) | PG·Keycloak·Gateway·경로 선언 |
| [platform/install.py](../vagrant/payload/platform/install.py) | 인증서·비밀번호·Argo CD·OIDC 초기 설정 |
| [resume/common.py](../vagrant/payload/resume/common.py) | 플랫폼 함수 재사용, SSH·준비 대기 |
| [resume/storage.py](../vagrant/payload/resume/storage.py) | Rook·Ceph·CSI 설치 순서 |
| [resume/check-ceph-disk.py](../vagrant/payload/resume/check-ceph-disk.py) | OS 디스크나 다른 데이터를 Ceph가 사용하지 않도록 검사 |
| [resume/ceph-values.yaml](../vagrant/payload/resume/ceph-values.yaml) | Rook 운영 도구의 배치·자원량 |
| [resume/csi-values.yaml](../vagrant/payload/resume/csi-values.yaml) | 필요한 RBD 드라이버만 사용 |
| [resume/ceph.yaml](../vagrant/payload/resume/ceph.yaml) | Ceph 클러스터·풀·StorageClass·Dashboard 경로 |
| [resume/install.py](../vagrant/payload/resume/install.py) | 이력서 인증·파일·GitOps 배포 연결 |
| [resume/publish.py](../vagrant/payload/resume/publish.py) | HTML·PDF 전송을 하나의 방식으로 처리 |
| [resume/monitoring.yaml](../vagrant/payload/resume/monitoring.yaml) | 수집 대상·Prometheus·저장소·통신 허용 |
| [resume/monitoring.py](../vagrant/payload/resume/monitoring.py) | 위 설정 적용과 Ceph API 연결 |
| [gitops/.../kustomization.yaml](../gitops/vagrant/resume/kustomization.yaml) | Argo CD가 적용할 namespace와 YAML 목록 |
| [gitops/.../resources.yaml](../gitops/vagrant/resume/resources.yaml) | 이력서 앱·인증 프록시·저장소·접근 정책 |
