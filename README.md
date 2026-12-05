# Kubernetes 이력서 서비스 실습

Windows의 Vagrant·VirtualBox VM 4대에 Kubespray로 Kubernetes를 구성했다. Cilium Gateway가 HTTPS를 처리하고, Keycloak 로그인 후 Ceph에 저장한 이력서를 제공한다. Argo CD는 이력서 애플리케이션을 GitOps로 배포한다.

## AWS 실행 환경

`codex/aws-kubespray` 브랜치는 동일한 구조를 서울 리전 EC2 4대에 배포한다. EKS 대신 Kubespray로 Kubernetes를 직접 관리하며 공인 HTTPS, Ceph RBD, 새 로그인 계정과 인증서 자동 갱신을 구성했다.

- [AWS 이력서 웹사이트](https://52.79.136.74/) · [Argo CD](https://52.79.136.74/argocd/)
- [AWS 운영·접속·비용·종료 절차](docs/aws.md)
- [AWS 실제 검증 기록](docs/aws-verification.md)

아래 문서는 보존한 **로컬 Vagrant 환경**의 기준이다. AWS의 주소·계정·상태·비용은 위 문서와 구분한다.

## 읽는 순서

1. [설치·점검·종료 절차](docs/vagrant.md): 단계별 명령, 선행 조건, 정상 기준
2. [플랫폼 구조·접속·TLS](docs/platform.md): 노드 배치, Keycloak·Argo CD·PostgreSQL
3. [이력서·Ceph·접근 권한](docs/resume.md): `service-resume`, 저장·열람·콘텐츠 교체
4. [Prometheus·Ceph 그래프](docs/monitoring.md): 수집 대상, 보관 정책, 검증
5. [제출 검증 결과](docs/verification.md): 실행한 검사와 검증 범위

설계 변경과 장애 대응은 [초기 구축 기록](docs/history/2026-12-bootstrap.md), [PG Ceph 이전](docs/postgres-ceph.md), [문서·스크립트 정리 기록](docs/history/2026-12-cleanup.md)에 남겼다. [AWS 아키텍처](docs/architecture.md)는 **2차 배포 전 설계**이며 현재 로컬 환경의 설치 결과·비용과 구분한다.

## 현재 구성

| 항목 | 구성 |
|---|---|
| VM | Control Plane 1, Worker 2, Bastion 1 · 메모리 배정 합계 19GiB |
| 클러스터 | Kubernetes·containerd·Cilium, Kubespray 설치 |
| 진입점 | Worker 1 Cilium Gateway · HTTPS 8443, 경로별 HTTPRoute |
| 인증 | Keycloak + PostgreSQL, 이력서 OAuth2 Proxy, Argo CD OIDC |
| 저장소 | Ceph RBD: PG 4Gi, 이력서 1Gi, Prometheus 1Gi |
| 배포 | `codex/vagrant-lab` 브랜치의 `gitops/vagrant/resume`을 Argo CD가 동기화 |
| 관측 | 기존 Ceph exporter + 단일 Prometheus + Ceph Dashboard |

현재 접속 주소는 **[이력서 웹사이트](https://192.168.56.11:8443/)**다. VirtualBox host-only 주소로 현재 PC에서 접근하며 인터넷 공개 주소는 아니다. [서비스별 주소·계정·로컬 CA](docs/platform.md#접속과-계정)를 확인한다.

PG·Ceph·진입점은 단일 구성이다. Ceph의 복제본 1과 커널 인증키 호환 경고를 그대로 표시한다. 데이터 이중화·자동 인증서 갱신·정기 외부 백업은 구성하지 않았다.

## 실행 진입점

Windows PowerShell에서 저장소의 `vagrant/lab.ps1`을 실행한다. 기본 명령은 `help`다.

```powershell
# 현재 PC의 WSL 체크아웃. 다른 PC에서는 이 경로만 변경한다.
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab help
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all
```

새 설치는 `check → validate → up → cluster → smoke → storage → platform → resume → monitoring` 순서다. 이미 설치한 환경은 `status`와 `verify`로 확인한다. 상세 명령과 실패 시 확인 방법은 [실행 절차](docs/vagrant.md)를 따른다.

## 저장소 구성

```text
apps/resume/                 공개 샘플 HTML
.local/resume-content/       비공개 실제 HTML·PDF, Git 제외
kubespray/group_vars/        Kubernetes·Cilium 공통 설정
gitops/vagrant/resume/       Argo CD 애플리케이션 선언
docs/                       설치·구조·검증 문서
vagrant/lab.ps1              Windows CLI
vagrant/lab.json             VM 사양·IP·Kubespray 버전
vagrant/payload/verify-lab.py 단계별 상태·기능 검증
vagrant/payload/platform/    PG·Keycloak·Argo CD·TLS
vagrant/payload/resume/      storage.py / install.py / monitoring.py
vagrant/tests/              설정·검증기 회귀 검사
```

실제 이력서와 비밀번호·키·SQL 백업은 공개 저장소에 포함하지 않는다. 새 체크아웃은 샘플 이력서를 사용하며 비공개 파일을 준비한 환경에서만 실제 이력서를 게시한다.
