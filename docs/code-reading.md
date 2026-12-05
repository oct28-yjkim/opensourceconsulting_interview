# 코드 읽기

먼저 브라우저 요청 하나를 따라간다. **Gateway → 로그인 프록시 → Nginx → Ceph 파일** 순서다. 로그인 프록시는 Keycloak에 사용자를 확인하고, Keycloak은 PG에 계정을 저장한다. Argo CD는 웹 요청을 처리하지 않고 Git의 YAML을 Kubernetes에 적용한다.

## 1. VM부터 확인하기

[lab.json](../vagrant/lab.json)은 VM 사양표다. `name`은 VM 이름 접두사, `box`·`box_version`은 OS 이미지, `kubespray_tag`·`kubespray_commit`은 설치 도구 버전이다. `nodes`의 `ip`, `cpus`, `memory_mb`는 각 VM의 주소·CPU·메모리다. `data_disk_gb`는 OS와 별도의 디스크이며 `data_disk_name`과 함께 기존 디스크를 식별하므로 함부로 바꾸지 않는다. `host_https_port`는 Windows localhost의 보조 접속 포트다. 로그인에는 README의 기본 주소를 사용한다.

[Vagrantfile](../vagrant/Vagrantfile)은 위 사양을 읽어 VM을 만든다. `nodes.each` 아래가 **VM 한 대에 반복할 작업**이다. `private_network`는 PC와 VM 사이 주소, `forwarded_port`는 Windows 포트와 VM 포트 연결이다. `provision`은 VM 생성 후 파일 복사나 명령 실행이다. Bastion에만 Kubespray와 설치 소스를 넣는다.

[lab.ps1](../vagrant/lab.ps1)은 Windows 실행 창구다. 맨 위 `param`은 받을 명령, `Stage-Lab`은 소스·키 준비, `Invoke-Vagrant`는 Vagrant 실행, 맨 아래 `$commands`는 실제로 실행할 설치 파일 표다. VM 상태는 `%LOCALAPPDATA%\InterviewLab\vagrant`에 남는다. 복사할 때 만드는 `.source-files` 목록으로 Windows·Bastion의 구형 코드만 정리하며, 개인 이력서와 설치 상태는 보존한다.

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
| `{{ .Values.이름 }}` | Helm이 values.yaml 또는 설치 입력으로 바꾸는 자리 |
| `argocd.argoproj.io/sync-wave` | 같은 Application에서 작은 번호부터 적용하고 준비를 기다림 |
| `argocd.argoproj.io/hook: Sync` | 동기화 중 실행하는 Job. 성공해야 다음 wave로 진행 |

리소스별로 맨 위 주석을 먼저 읽고 `metadata → spec`을 따라간다. `Deployment`는 앱 실행, `Service`는 앱의 내부 주소, `PVC`는 저장소 요청, `NetworkPolicy`는 통신 허용 조건이다. `Gateway`는 입구, `HTTPRoute`는 URL별 목적지다.

## 4. 이력서 요청을 코드에서 따라가기

[gitops/vagrant/resume/resources.yaml](../gitops/vagrant/resume/resources.yaml) 안에서 다음 이름을 검색한다.

1. **HTTPRoute `resume`**: `/` 요청을 `resume-auth:4180`으로 보낸다.
2. **Deployment `resume-auth`**: `oidc-issuer-url`에서 Keycloak을 찾고 `allowed-group`으로 열람 자격을 확인한다. `redirect-url`은 로그인 결과를 돌려받는 주소다. 인증 성공 시 `upstream`인 Nginx로 요청을 보낸다.
3. **Service / Deployment `resume-web`**: Service가 같은 `app` 라벨의 Pod로 연결한다. Nginx 설정은 `resume-nginx` ConfigMap에 있다.
4. **PVC `resume-content`**: `rook-resume-rbd`로 요청한 디스크다. Nginx는 `/usr/share/nginx/html`에 읽기 전용으로 연결한다.
5. **NetworkPolicy `resume-only-auth`**: 로그인 프록시를 거치지 않은 Nginx 접근을 막는다.

`service-resume`은 이 구현에서 **Nginx Pod의 Kubernetes ServiceAccount 이름**이다. `serviceAccountName: service-resume`으로 연결한다. 웹사이트 로그인 사용자 `viewer`와는 다른 계정이다. Kubernetes API 접근 토큰도 자동 마운트하지 않는다.

## 5. 자동 설치 코드를 따라가기

1. `lab cluster`는 [cluster.sh](../vagrant/payload/cluster.sh)에서 Kubespray를 실행한 뒤 [platform/install.py](../vagrant/payload/platform/install.py)를 호출한다.
2. Python의 `main()`은 디스크를 검사하고 비밀번호·인증서를 재사용한다. `install_argocd()`로 Argo CD를 준비한 뒤 상위 `lab` Application 하나를 등록한다.
3. [applications.yaml](../gitops/bootstrap/templates/applications.yaml)은 `platform`과 `resume`을 별도로 정의한다. `sources`는 공식 Rook·CSI 차트와 우리의 플랫폼 설정을 조합한다.
4. [health.yaml](../vagrant/payload/platform/health.yaml)은 자식 Application이 Synced·Healthy이고 Hook도 성공했는지 확인한다. 부모의 wave 20은 platform이 준비될 때까지 기다린다.
5. 플랫폼 YAML의 wave는 README 순서표를 따른다. [identity.py](../gitops/platform/files/identity.py)는 Keycloak API로 realm·클라이언트·그룹을 설정한다. Job에는 Kubernetes API 토큰이 없다.
6. [seed.yaml](../gitops/vagrant/resume/seed.yaml)은 빈 PVC에만 샘플을 넣는다. 기존 HTML·PDF는 변경하지 않는다.

`Application`은 **어느 Git 경로를 어느 클러스터에 적용할지** 정한다. `AppProject`는 **허용 저장소·namespace·리소스 종류**를 제한한다. 플랫폼에는 클러스터 범위의 CRD·StorageClass 등이 필요하지만 이력서 프로젝트에는 허용하지 않는다.

`p`는 파일 게시 코드가 bootstrap의 함수를 재사용하기 위해 붙인 이름이다. `p.kubectl(...)`은 터미널 명령이고 `p.apply({...})`는 사전을 YAML로 바꿔 적용한다. `assert`와 `raise`는 잘못된 디스크·비밀번호·상태에서 설치를 멈춘다. 비밀번호는 Git에 없으며 재실행 때 새로 만들지 않는다.

[resume/publish.py](../vagrant/payload/resume/publish.py)는 비공개 HTML·PDF를 임시 쓰기 Pod로 전달한다. 교체 전에 기존 파일을 Bastion에 백업하고 SHA-256으로 전송 결과를 확인한다. 실제 이력서를 GitOps ConfigMap에 넣지 않는다.

## 남겨 둔 파일과 필요한 이유

| 파일 | 필요한 이유 |
|---|---|
| [README.md](../README.md) | 구조·설치 두 단계·sync wave·접속·점검 |
| [docs/code-reading.md](../docs/code-reading.md) | 이 읽기 안내와 파일 목록 |
| [docs/resume-presentation.md](../docs/resume-presentation.md) | 면접 제출용 Vagrant·AWS 구성 비교 |
| [.gitignore](../.gitignore) | 비밀번호·실제 이력서·VM 데이터를 Git에서 제외 |
| [.gitattributes](../.gitattributes) | Windows/Linux 줄바꿈 통일 |
| [kubespray/group_vars/k8s_cluster.yml](../kubespray/group_vars/k8s_cluster.yml) | Kubernetes·Cilium 설치 옵션 |
| [vagrant/lab.json](../vagrant/lab.json) | VM 사양·주소·Kubespray 버전 |
| [vagrant/Vagrantfile](../vagrant/Vagrantfile) | VM·네트워크·전용 디스크 생성 |
| [vagrant/lab.ps1](../vagrant/lab.ps1) | Windows의 실행 창구. up·cluster·bootstrap·check·publish |
| [vagrant/scripts/common.sh](../vagrant/scripts/common.sh) | VM 기본 패키지·SSH 공개키 |
| [vagrant/scripts/bastion.sh](../vagrant/scripts/bastion.sh) | Bastion 패키지·접속키 준비 |
| [vagrant/scripts/refresh-payload.sh](../vagrant/scripts/refresh-payload.sh) | 설치 소스 복사·구형 코드 정리, 데이터 보존 |
| [vagrant/payload/setup-kubespray.sh](../vagrant/payload/setup-kubespray.sh) | 고정 버전 Kubespray·Python 환경 |
| [vagrant/payload/render-inventory.py](../vagrant/payload/render-inventory.py) | VM 주소를 Ansible inventory로 변환 |
| [vagrant/payload/cluster.sh](../vagrant/payload/cluster.sh) | Kubespray 완료 후 Argo CD bootstrap 자동 실행 |
| [vagrant/payload/time-sync.sh](../vagrant/payload/time-sync.sh) | 시간 오차로 TLS·로그인이 실패하는 문제 방지 |
| [vagrant/payload/check.sh](../vagrant/payload/check.sh) | 노드·PVC·플랫폼·Application 상태 조회 |
| [vagrant/payload/platform/config.yaml](../vagrant/payload/platform/config.yaml) | Argo CD 버전·저장소·접속 설정 |
| [vagrant/payload/platform/install.py](../vagrant/payload/platform/install.py) | 디스크 검사·Secret·Argo CD·상위 Application 최초 준비 |
| [vagrant/payload/platform/health.yaml](../vagrant/payload/platform/health.yaml) | 자식 Application·Ceph의 준비 상태 판정 |
| [vagrant/payload/resume/common.py](../vagrant/payload/resume/common.py) | 파일 게시에서 kubectl·대기 함수 재사용 |
| [vagrant/payload/resume/check-ceph-disk.py](../vagrant/payload/resume/check-ceph-disk.py) | OS 디스크와 다른 데이터를 Ceph가 사용하지 않도록 검사 |
| [vagrant/payload/resume/publish.py](../vagrant/payload/resume/publish.py) | 개인 이력서 게시·기존 파일 백업 |
| [gitops/bootstrap/Chart.yaml](../gitops/bootstrap/Chart.yaml) | 상위 Helm 차트 이름 |
| [gitops/bootstrap/values.yaml](../gitops/bootstrap/values.yaml) | 저장소·환경 주소·디스크 입력 |
| [gitops/bootstrap/templates/applications.yaml](../gitops/bootstrap/templates/applications.yaml) | platform → resume 순서와 자동 동기화 정책 |
| [gitops/platform/Chart.yaml](../gitops/platform/Chart.yaml) | 플랫폼 Helm 차트 이름 |
| [gitops/platform/values.yaml](../gitops/platform/values.yaml) | 플랫폼 주소·이미지 버전 |
| [gitops/platform/rook-values.yaml](../gitops/platform/rook-values.yaml) | Rook·CSI Operator 자원량과 배치 |
| [gitops/platform/csi-values.yaml](../gitops/platform/csi-values.yaml) | RBD 드라이버와 최소 자원량 |
| [gitops/platform/templates/ceph.yaml](../gitops/platform/templates/ceph.yaml) | CephCluster·풀·StorageClass·Dashboard 경로 |
| [gitops/platform/templates/services.yaml](../gitops/platform/templates/services.yaml) | PG·Keycloak·Gateway·접근 정책 |
| [gitops/platform/templates/monitoring.yaml](../gitops/platform/templates/monitoring.yaml) | Prometheus·PVC·FSID 주입 |
| [gitops/platform/templates/configure.yaml](../gitops/platform/templates/configure.yaml) | Keycloak·Dashboard 설정 Job과 비밀정보 참조 |
| [gitops/platform/files/identity.py](../gitops/platform/files/identity.py) | 기존 계정을 유지하며 로그인 클라이언트·그룹 설정 |
| [gitops/platform/files/prometheus.yml](../gitops/platform/files/prometheus.yml) | Ceph mgr·exporter·Prometheus 수집 대상 |
| [gitops/vagrant/resume/kustomization.yaml](../gitops/vagrant/resume/kustomization.yaml) | 이력서 YAML·공개 샘플 ConfigMap 묶기 |
| [gitops/vagrant/resume/resources.yaml](../gitops/vagrant/resume/resources.yaml) | 웹·인증 프록시·PVC·계정·접근 정책 |
| [gitops/vagrant/resume/seed.yaml](../gitops/vagrant/resume/seed.yaml) | 기존 이력서를 보존하고 빈 PVC에만 샘플 입력 |
| [gitops/vagrant/resume/index.html](../gitops/vagrant/resume/index.html) | 새 설치의 공개 샘플 이력서 |
