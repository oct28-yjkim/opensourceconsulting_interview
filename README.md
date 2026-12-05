# 로그인해서 보는 이력서 서비스

Kubernetes 위에 로그인·배포·파일 저장·모니터링을 구성한 면접 실습이다. 사용자는 Keycloak으로 로그인하고, Nginx는 Ceph에 저장한 이력서를 읽어 제공한다. PostgreSQL은 Keycloak의 계정을 저장한다.

## 먼저 선택할 환경

| 환경 | 용도 | 실행 소스 |
|---|---|---|
| Vagrant | 내 PC에서 설치와 장애 대응 연습 | [`codex/vagrant-lab`](https://github.com/oct28-yjkim/opensourceconsulting_interview/tree/codex/vagrant-lab) |
| AWS | 외부에서 HTTPS로 접속하는 시연 | [`codex/aws-kubespray`](https://github.com/oct28-yjkim/opensourceconsulting_interview/tree/codex/aws-kubespray) |

두 환경은 별도 클러스터다. 아직 `main`에 코드를 합치지 않았다. **선택한 환경의 브랜치와 설치 문서를 함께 사용한다.** AWS 브랜치의 `vagrant/payload`는 AWS에서 호출하는 설치 도구 경로이며, 로컬 Vagrant 실행 파일과 내용이 다르다.

현재 PC의 정식 소스는 WSL에 있다.

```text
/home/yjkim/work/opensourceconsulting_interview      # Vagrant
/home/yjkim/work/opensourceconsulting_interview-aws  # AWS
```

Windows의 `Documents/ChatGPT/Interview`에 남은 예전 코드 복사본으로 설치하지 않는다. Vagrant VM 실행 상태는 별도로 `%LOCALAPPDATA%\InterviewLab\vagrant`에 보관한다. AWS Terraform state는 AWS 체크아웃의 `infra/terraform.tfstate`에 보관한다.

## 읽는 순서

| 문서 | 답하는 질문 |
|---|---|
| [구성도](docs/architecture.md) | 서버·서비스·계정은 어떻게 연결되는가? |
| [Vagrant 설치](docs/vagrant.md) | PC에서 무엇을 어떤 순서로 실행하고 확인하는가? |
| [AWS 설치](docs/aws.md) | EC2 준비부터 GitOps 설치·외부 접속까지 어떻게 진행하는가? |
| [실행 흐름](docs/code-reading.md) | 어떤 순서로 실행하고, 결과와 코드를 어떻게 확인하는가? |

새 Vagrant 설치는 `lab up` → `lab cluster`다. AWS는 인증·도구·계획 검토 후 EC2 → Kubespray → bootstrap 순서다. **이미 설치된 환경의 재실행은 각 설치 문서의 ‘기존 환경’ 항목을 따른다.**

## 설치 책임

```text
Vagrant / Terraform   서버·네트워크·디스크
Kubespray             Kubernetes·Cilium
bootstrap             비공개 Secret·TLS·Argo CD·상위 lab Application
Argo CD platform      Ceph·PostgreSQL·Keycloak·Gateway·Prometheus
Argo CD resume        로그인 프록시·웹·이력서 PVC·빈 볼륨의 샘플 초기화
```

공개 Git에는 설치 코드와 샘플만 둔다. 비밀번호·SSH 개인키·실제 이력서·DB 백업은 `.local` 또는 Bastion의 비공개 경로에 둔다. Ceph 복제 1, 단일 제어 노드 구성으로 HA는 제공하지 않는다.

문서는 현재 소스의 호출 관계를 기준으로 작성했다. 기존 환경의 GitOps 전환과 기능 점검은 수행했으나, **빈 환경에서 전체 설치하는 절차는 별도 재검증이 필요하다.** 문서 정리 작업에서는 VM·AWS 자원을 새로 만들거나 재시작하지 않았다.
