# Vagrant 설치와 운영

PC의 VirtualBox에 VM 4대를 만듭니다. 명령은 **WSL Ubuntu의 저장소 루트**에서 실행합니다. 소스는 Linux 파일시스템(`~/work/…`)에 두고, VM 실행 상태는 기존 Windows 폴더를 사용합니다.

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
4. WSL에서는 1 vCPU로 부팅한 뒤 나머지 CPU를 연결해 `lab.json`의 개수를 맞춥니다. 게스트 시간원은 `acpi_pm`을 사용합니다. 이 PC의 VirtualBox/Hyper-V 다중 CPU 부팅 멈춤을 피하기 위한 처리이며, 재시작도 `up`으로 실행합니다. 호스트 설정은 변경하지 않습니다.

완료 기준: `cp1`, `worker1`, `worker2`, `bastion`이 모두 `running`. 이 단계에서는 Kubernetes와 앱을 설치하지 않습니다.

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

`bootstrap`은 전용 Ceph 디스크와 기존 PostgreSQL PVC를 확인하고, 비밀번호·로컬 CA·TLS Secret·Argo CD를 준비합니다. 이어 `lab` Application을 만들면 Argo CD가 **platform → resume**을 자동 배포합니다. 세 앱이 정상화된 뒤 로그인·권한·모니터링을 검사합니다.

`trust-ca`는 생성한 공개 CA 인증서를 Windows 현재 사용자 인증서 저장소에 등록합니다. 개인키는 등록하지 않습니다. Windows가 보안 경고를 표시하면 인증서 이름 `Interview Vagrant Local CA`를 확인하고 승인합니다.

| 화면 | 기본 주소 |
|---|---|
| 이력서 | https://192.168.56.11:8443/ |
| Argo CD | https://192.168.56.11:8443/argocd/ |
| Keycloak 관리 | https://192.168.56.11:8443/auth/admin/master/console/ |
| Ceph Dashboard | https://192.168.56.11:8443/ceph-dashboard/ |

계정은 `.local/vagrant/access/web-access.json`에 저장됩니다. 비밀번호를 Git이나 문서에 넣지 않습니다.

## 5. 이력서 게시와 점검

```bash
mkdir -p .local/vagrant/resume-content
# 이 폴더에 index.html, 필요하면 resume.pdf를 복사한다.
./scripts/lab.sh vagrant publish
./scripts/lab.sh vagrant check --deep
```

`publish`는 기존 HTML·PDF를 Bastion에 백업하고 Ceph PVC의 파일을 교체합니다. HTML이 있어야 하며 PDF는 선택입니다. 샘플로 되돌리는 작업도 명시적으로 파일을 준비하고 게시해야 합니다.

## 기존 환경을 main으로 전환

VM을 다시 만들거나 디스크를 초기화하지 않습니다.

```bash
./scripts/lab.sh vagrant adopt /기존/저장소/경로
./scripts/lab.sh vagrant sync
./scripts/lab.sh vagrant bootstrap
```

`adopt`는 개인 콘텐츠만 새 `.local/vagrant`로 복사합니다. VM 상태는 기존 Windows 실행 폴더를 계속 사용합니다. WSL SSH 키 사본은 Linux의 `.local/vagrant/ssh-keys`에 0600 권한으로 보관합니다. 이미 준비된 VM에는 host-only IP로 접속하며, 새 VM의 초기 SSH 포트는 WSL 내부 호스트 인터페이스에 바인딩합니다.

## 중단·재개와 오류 확인

```bash
./scripts/lab.sh vagrant halt          # 정상 종료
./scripts/lab.sh vagrant up            # 기존 VM 다시 시작
./scripts/lab.sh vagrant check
./scripts/lab.sh vagrant ssh bastion   # Bastion에서 kubectl 사용
```

설치 실패 시 실패한 단계부터 다시 실행합니다. 디스크 식별자나 기존 PVC가 다르다는 오류는 자동 복구하지 않습니다. 해당 데이터와 설정을 먼저 확인합니다. WSL 접속 오류가 나면 `status`로 VM 상태를 확인하고, 소스와 기존 실행 폴더가 올바른지 확인합니다.

## 백업 후 새로 만들기

재생성하면 기존 VM과 Ceph 데이터가 삭제됩니다. 실제 이력서와 Bastion의 비공개 web state, PostgreSQL dump를 PC에 백업하고 복원 가능 여부를 먼저 확인합니다. 백업을 확인한 뒤 다음 순서로 실행합니다.

```bash
./scripts/lab.sh vagrant destroy --confirm-lab
./scripts/lab.sh vagrant up
./scripts/lab.sh vagrant cluster
./scripts/lab.sh vagrant bootstrap
./scripts/lab.sh vagrant trust-ca
./scripts/lab.sh vagrant publish
```

새 DB와 빈 Ceph PVC에서 샘플 배포가 먼저 완료됩니다. `publish`는 보관해 둔 실제 이력서를 게시합니다. 새 비밀번호는 `access/web-access.json`에서 확인하며, 이전 비밀번호·DB는 백업에 보존됩니다.
