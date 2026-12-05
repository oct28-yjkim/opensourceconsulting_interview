# Kubernetes 면접 실습 환경

1차는 로컬 Vagrant와 VirtualBox로 Kubernetes를 구성하고, 2차는 AWS EC2로 옮긴다.

- [1차 Vagrant 실행 가이드](docs/vagrant.md)
- [문서·스크립트 정리 및 단계별 실행 계획](docs/cleanup-plan.md)
- [Argo CD·Keycloak 웹 접속과 운영](docs/platform.md)
- [이력서·PDF·Rook-Ceph·검증 결과](docs/resume.md)
- [최소 Prometheus·Ceph 그래프](docs/monitoring.md)
- [PostgreSQL Ceph 이전·백업](docs/postgres-ceph.md)
- [2차 AWS 아키텍처 기준안](docs/architecture.md)
- [공통 Kubespray 설정](kubespray/group_vars/k8s_cluster.yml)

기본 로컬 구성은 Control Plane 1대, Worker 2대, Bastion 1대이며 VM 메모리 합계는 19 GiB다. Cilium Gateway API가 Worker 1에서 HTTPS 요청을 받아 이력서, Argo CD, Keycloak, Ceph Dashboard로 전달한다. 이력서는 Keycloak 로그인 후 열람하며, `service-resume` ServiceAccount로 실행되는 Nginx가 Ceph의 파일을 읽기 전용으로 제공한다. Argo CD도 Keycloak SSO를 사용한다. PostgreSQL은 Worker 2에서 실행하며 Keycloak 데이터를 Ceph RBD PVC 4Gi에 저장한다.

이력서 웹사이트: **https://192.168.56.11:8443/** · 계정 `viewer`. 비밀번호는 `%LOCALAPPDATA%\InterviewLab\vagrant\.generated\web-access.json`의 `resume_viewer` 항목에서 확인한다. 이 주소는 현재 PC의 host-only 주소이며 인터넷에 공개되지 않았다. 인증서 신뢰 설정은 [웹 플랫폼 가이드](docs/platform.md)를 참고한다.

```text
opensourceconsulting_interview/
├─ docs/
│  ├─ vagrant.md              # 로컬 실행·검증·중단·AWS 전환
│  ├─ platform.md             # HTTPS·Argo CD·Keycloak·PostgreSQL
│  ├─ resume.md               # 이력서·Ceph·읽기 전용 보호·검증
│  └─ architecture.md         # AWS 단계의 목표 구조
├─ apps/resume/              # 공개 가능한 샘플 이력서 HTML
├─ .local/resume-content/    # 비공개 실제 HTML·PDF (Git 제외)
├─ gitops/vagrant/resume/     # Argo CD가 동기화하는 애플리케이션 설정
├─ kubespray/group_vars/      # 로컬과 AWS에서 재사용할 설정
└─ vagrant/
   ├─ lab.ps1                # Windows 실행 진입점
   ├─ lab.json               # VM 사양·IP·고정 버전
   ├─ Vagrantfile
   ├─ scripts/               # VM 초기 설정
   ├─ payload/               # Bastion에서 실행할 Kubespray·접속 검증
   └─ tests/                 # 설정 간 일관성 검사
```

Windows PowerShell에서 아래 명령으로 사전 상태를 확인한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1' check
```

Vagrant와 VirtualBox 설치 후 `deploy` 명령으로 VM 생성 → Kubernetes 설치 → HTTP 접속 검증을 순서대로 실행한다. 이어서 `storage`로 Rook-Ceph를, `platform`으로 Ceph PVC를 사용하는 PostgreSQL·Keycloak·Argo CD와 HTTPS를, `resume`으로 Dashboard·Prometheus·이력서 로그인과 GitOps 배포를 구성한다. 기존 local PV의 PG 데이터 이전은 `pg-ceph`를 사용한다. 이미 설치한 환경은 `up`으로 켜고 `halt`로 정상 종료한다. 자세한 준비 조건과 단계별 실행 범위는 실행 가이드에 있다.
