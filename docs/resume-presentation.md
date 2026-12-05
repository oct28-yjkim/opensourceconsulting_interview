# Kubernetes on Resume Presentation 구축

Vagrant와 AWS EC2 비교 | 작성: oct28-yjkim | 기준일: 2026-12-05

Control Plane 1대와 Worker 2대에 로그인 기반 이력서 서비스를 구성했다. Vagrant는 PC에서 구성과 동작을 확인하는 환경이고, AWS는 외부 면접관이 접속할 환경이다. Bastion은 설치·관리용으로 두며 Kubernetes 노드에는 포함하지 않는다. 과제 요구사항인 물리 구성, 논리 구성, URL, ServiceAccount, 구축의견, 시행착오와 화면 증빙을 기준으로 정리했다.

## 1. 물리 구성: 서버와 네트워크 배치

여기서 물리 구성은 실제 사용한 PC·VM·EC2·디스크·네트워크의 배치를 뜻한다. AWS 물리 호스트 자체를 직접 구성한 것은 아니며 EC2 인스턴스 위에 Kubernetes를 설치했다.

```mermaid
flowchart LR
  subgraph L[Windows PC / VirtualBox / x86-64]
    LB[Bastion .5 / 2GiB]
    LC[cp1 .10 / 3GiB]
    L1[worker1 .11 / 8GiB]
    L2[worker2 .12 / 6GiB]
    LD[Ceph raw VDI 20GiB]
    LB -. SSH .-> LC
    LB -. SSH .-> L1
    LB -. SSH .-> L2
    L1 --- LD
  end
  LP[PC 브라우저] -->|host-only 192.168.56.0/24 / HTTPS 8443| L1
  subgraph A[AWS 서울 / ap-northeast-2a / ARM64]
    AB[Bastion 10.42.10.5 / t4g.small]
    AC[cp1 10.42.10.10 / t4g.medium]
    A1[worker1 10.42.10.11 / t4g.large]
    A2[worker2 10.42.10.12 / t4g.large]
    AD[Ceph raw gp3 20GiB]
    AB -. 사설 SSH .-> AC
    AB -. 사설 SSH .-> A1
    AB -. 사설 SSH .-> A2
    A1 --- AD
  end
  AP[외부 브라우저] -->|HTTPS 443 / EIP 52.79.136.74| A1
  OP[관리자 / 허용 IP] -. SSH .-> AB
```

| 노드 | Vagrant: IP / vCPU / RAM | AWS: IP / 인스턴스 / vCPU / RAM |
|---|---|---|
| Bastion | 192.168.56.5 / 2 / 2GiB | 10.42.10.5 / t4g.small / 2 / 2GiB |
| cp1 | 192.168.56.10 / 2 / 3GiB | 10.42.10.10 / t4g.medium / 2 / 4GiB |
| worker1 | 192.168.56.11 / 2 / 8GiB | 10.42.10.11 / t4g.large / 2 / 8GiB |
| worker2 | 192.168.56.12 / 2 / 6GiB | 10.42.10.12 / t4g.large / 2 / 8GiB |

Vagrant 메모리 배정 합계는 19GiB, AWS는 22GiB다. worker1은 Gateway·Argo CD·Ceph, worker2는 이력서·Keycloak·PG·Prometheus를 실행한다. 두 환경 모두 단일 Control Plane·단일 Ceph OSD 구성이다.

AWS는 VPC `10.42.0.0/16`, public subnet `10.42.10.0/24`를 사용한다. 노드별 공인 IPv4로 다운로드하며 관리 접속은 Bastion 경유 사설 SSH로 제한한다. worker1의 443과 인증서 발급용 80만 공개하고, Bastion의 SSH는 관리자 IP /32로 제한한다. EKS·NAT Gateway·ALB/NLB는 사용하지 않는다. AWS 디스크는 OS gp3 20GiB × 4와 Ceph raw gp3 20GiB × 1, 합계 100GiB다.

Vagrant worker2의 기존 5GiB 디스크와 local PG PVC는 복구용으로 보존한다. 현재 PG의 데이터 볼륨은 Ceph이며 해당 local 디스크를 사용하지 않는다.

## 2. 논리 구성: 요청·인증·배포·저장 흐름

```mermaid
flowchart TD
  B[브라우저] -->|HTTPS| G[Cilium Gateway / TLS 종료]
  G -->|/| O[OAuth2 Proxy]
  O <-->|OIDC 로그인| K[Keycloak]
  G -->|로그인 경로| K
  O -->|인증된 요청만 전달| W[Nginx / resume-web]
  K --> P[PostgreSQL / 계정 DB]
  G -->|/argocd| A[Argo CD]
  R[Git의 환경별 YAML] -->|동기화| A
  A -. 앱 배포 .-> W
  A -. 앱 배포 .-> O
  W -->|읽기 전용 PVC 1Gi| C[Ceph RBD]
  P -->|PVC 4Gi| C
  M[Prometheus] -->|지표 수집| X[Ceph exporter]
  M -->|PVC 1Gi| C
  D[Ceph Dashboard] -->|내부 API 조회| M
```

| 구분 | Vagrant | AWS |
|---|---|---|
| 외부 진입 | PC host-only, 8443 | 고정 EIP, 443 |
| TLS | 로컬 CA, 수동 신뢰·갱신 | 공인 IP 인증서, 6시간마다 갱신 조건 확인 |
| 관리 화면 | 같은 Gateway의 경로로 접근 | Argo CD는 공개, Keycloak 관리·Ceph는 SSH 터널 |
| Kubernetes 설치 | Kubespray | Terraform으로 EC2 생성 후 Kubespray |
| GitOps 경로 | gitops/vagrant/resume | gitops/aws/resume |
| 노드 아키텍처 | amd64 | arm64 |
| 계정 데이터 | 로컬 Keycloak DB | AWS용 새 계정·비밀번호, 기존 DB 미이전 |

로그인하지 않은 사용자는 Keycloak으로 이동하고, `resume-viewers` 그룹으로 확인된 사용자만 이력서를 열람한다. OAuth2 Proxy를 거치지 않은 Nginx 접근은 NetworkPolicy로 차단한다. TLS는 Gateway에서 종료하며 내부 웹 연결은 HTTP다. PostgreSQL은 로그인 계정 DB이고, 이력서 파일은 Ceph PVC에 저장한다.

PG 4Gi, 이력서 1Gi, Prometheus 1Gi는 모두 `rook-resume-rbd` StorageClass를 사용한다. PV의 `Retain`은 PVC 삭제 후 실제 볼륨을 보존하는 정책이며 백업이나 이중화를 뜻하지 않는다. Prometheus는 단일 인스턴스이고 시계열 보관은 24시간/256MB 기준이다. WAL 등을 위한 여유 공간은 별도로 필요하다.

Vagrant의 현재 설치는 Kubespray 이후 Argo CD가 `platform`과 `resume`을 순서대로 배포한다. 플랫폼에는 Ceph·PG·Keycloak·Gateway·Prometheus가 포함된다. AWS는 별도 브랜치의 기존 설치 경로를 유지한다. 최신 설치 순서와 sync wave는 [README](../README.md)를 따른다. GitOps가 이력서 PDF 본문을 저장하는 것은 아니며, 관리자가 비공개 게시 작업으로 파일을 PVC에 올린다.

## 3. 웹페이지 주소와 접근 방법

외부 제출용 주소는 **[https://52.79.136.74/](https://52.79.136.74/)** 다. Vagrant의 192.168.56.x 주소는 현재 PC 내부에서만 접근한다. 인증정보는 문서·공개 Git에 포함하지 않고 열람 대상에게 별도로 전달한다.

| 화면 | Vagrant | AWS |
|---|---|---|
| 이력서 | https://192.168.56.11:8443/ | https://52.79.136.74/ |
| PDF | https://192.168.56.11:8443/resume.pdf | https://52.79.136.74/resume.pdf |
| Argo CD | https://192.168.56.11:8443/argocd/ | https://52.79.136.74/argocd/ |
| Keycloak 관리 | https://192.168.56.11:8443/auth/admin/master/console/ | http://127.0.0.1:18081/auth/admin/master/console/ (터널) |
| Ceph Dashboard | https://192.168.56.11:8443/ceph-dashboard/ | http://127.0.0.1:17000/ceph-dashboard/ (터널) |
| Prometheus | 클러스터 내부 Service | 클러스터 내부 Service |

웹 열람 계정은 `viewer`, Argo CD 운영자는 `operator`, Keycloak 관리자는 `lab-admin`, Ceph 관리자는 Ceph의 `admin`이다. 환경별 비밀번호는 서로 다르다. `viewer`에는 Argo CD 관리 권한을 주지 않는다.

AWS 관리 화면은 WSL의 AWS 저장소에서 아래 명령을 **각각 별도 터미널**에 실행하고 터널을 유지한 상태에서 접속한다.

```bash
cd ~/work/opensourceconsulting_interview-aws
bash scripts/aws-lab.sh keycloak-tunnel
# 다른 터미널에서
bash scripts/aws-lab.sh ceph-tunnel
```

AWS 공개 Keycloak Route는 interview realm의 로그인·OIDC 경로와 필요한 정적 리소스로 제한한다. Ceph Dashboard에는 공개 Route가 없다. 터널의 `127.0.0.1`은 해당 터널을 실행한 PC를 뜻하며 외부 면접관에게 전달할 공인 주소가 아니다.

## 4. 구축된 ServiceAccount

두 환경의 이력서 Nginx Pod는 namespace `resume`의 **`service-resume`** 을 사용한다. 이것은 Pod의 Kubernetes 신원이며 웹 사용자 `viewer`나 AWS IAM 계정과 다르다. 앱은 Kubernetes API를 호출할 필요가 없으므로 별도의 API 조회·변경 권한을 부여하지 않고 API 토큰 자동 마운트도 끈다.

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: service-resume
  namespace: resume
automountServiceAccountToken: false
---
# Deployment의 Pod 설정 발췌
spec:
  template:
    spec:
      serviceAccountName: service-resume
      automountServiceAccountToken: false
      containers:
        - name: nginx
          securityContext:
            readOnlyRootFilesystem: true
          volumeMounts:
            - name: content
              mountPath: /usr/share/nginx/html
              readOnly: true
```

| 보호 대상 | 적용한 방법 | 의미 |
|---|---|---|
| Kubernetes 리소스 | 변경·삭제 권한을 부여하지 않음 | SA로 API를 호출해도 권한 없는 작업은 거부 |
| API 인증정보 | ServiceAccount와 Pod의 automount=false | 앱에 불필요한 API 토큰을 전달하지 않음 |
| 이력서 파일 | PVC 읽기 전용 마운트, 파일 모드 0444 | 웹 컨테이너에서 원본 수정·삭제 차단 |
| 웹 요청 | Keycloak·그룹 검사, Nginx GET/HEAD 허용 | 인증된 열람만 허용, 웹 쓰기·삭제 거부 |
| 내부 우회 | NetworkPolicy·CiliumNetworkPolicy | Gateway→인증 프록시→Nginx 경로로 제한 |

ServiceAccount 권한과 파일 접근 권한은 별개다. RBAC만으로 파일 수정을 막을 수 없으므로 읽기 전용 마운트를 함께 적용했다. PVC의 `ReadWriteOnce`는 쓰기 금지 설정이 아니며 연결 범위에 관한 속성이다. `/tmp`만 임시 쓰기 공간으로 사용하고 이력서 데이터와 분리한다.

```bash
SA=system:serviceaccount:resume:service-resume
kubectl -n resume auth can-i patch deployments --as="$SA"
kubectl -n resume auth can-i delete pods --as="$SA"
kubectl -n resume auth can-i patch serviceaccounts --as="$SA"
kubectl -n resume auth can-i delete serviceaccounts --as="$SA"
kubectl -n resume auth can-i get secrets --as="$SA"
# 확인한 응답: 모두 no
```

AWS 인증서 갱신은 별도 `platform-gateway/acme-renewer` ServiceAccount가 담당한다. 해당 계정만 지정 TLS Secret 두 개(`platform-tls`, `platform-tls-staging`)의 get/patch/update 권한을 갖는다. 이력서 계정에 갱신 권한을 합치지 않는다. 일반 앱 ServiceAccount의 최소 권한과 토큰 미마운트는 [Kubernetes Service Accounts](https://kubernetes.io/docs/concepts/security/service-accounts/) 기준을 참고했다. 볼륨 접근 모드의 의미는 [Persistent Volumes](https://kubernetes.io/docs/concepts/storage/persistent-volumes/)를 따른다.

## 5. 구축의견과 시행착오

### 구축의견

Vagrant에서 클러스터·로그인·읽기 전용 파일 제공을 확인한 뒤 EC2로 같은 서비스 구조를 옮겼다. Kubernetes는 두 환경 모두 Kubespray로 설치해 인프라 제공자와 클러스터 구성을 분리했다. AWS에서는 공인 접속과 인증서 갱신, 관리 화면 접근 제한을 추가했다.

Argo CD는 선언한 앱 상태를 Git과 맞추고, Keycloak은 사용자 인증, Ceph는 앱의 영속 저장소를 담당한다. Bastion은 관리 접속을 모으는 역할이다. 단순 정적 이력서만 제공한다면 더 작은 구성이 가능하지만, 이 실습에서는 배포·인증·영속 저장소의 연결과 운영 경계를 확인하는 데 목적을 뒀다.

자원 절감을 위해 Control Plane·Ceph OSD·PG·Gateway는 단일 구성이다. 특히 Ceph OSD가 있는 worker1 장애 시 PG·이력서·Prometheus가 함께 영향을 받는다. 실제 서비스로 확대하려면 가용성 목표를 먼저 정하고 Control Plane/etcd, 저장 노드, DB와 진입점의 중복 구성을 검토해야 한다. 정기 외부 백업·복원, 인증서 만료 감시도 운영 과제로 남는다.

### 실제 시행착오: Ceph Dashboard 그래프 404

| 구분 | 내용 |
|---|---|
| 증상 | Dashboard 접속은 되지만 그래프에서 `/api/v1/query_range`에 대한 Invalid URL / No schema 오류 발생 |
| 원인 | Ceph Dashboard가 조회할 Prometheus의 절대 URL이 설정되지 않았고 수집 서버도 준비되지 않음 |
| 조치 | 단일 Prometheus 설치, Ceph mgr·exporter 및 자체 지표 수집, Dashboard 조회 주소를 `http://interview-prometheus.rook-ceph.svc.cluster.local:9090`으로 지정 |
| 확인 | 기존 검증에서 수집 대상 3개 UP, Dashboard 사용량 그래프 8개와 용량 기준 2개에 최근 데이터 반환 확인 |
| 배운 점 | 관리 화면 접속 성공과 지표 수집 성공은 별개다. 데이터 제공자, Service 주소, API 응답을 차례로 확인해야 함 |

이는 원래 과제의 시행착오 요구(증상·원인·조치)에 대한 사례다. 현재 상태 확인과 과거 검증 결과를 구분하며, 재부팅·장애 중 상태를 정상으로 기록하지 않는다.

## 6. 확인 결과와 화면 증빙

아래 표와 PDF 화면은 GitOps 관리 범위를 확장하기 전의 조회 결과다. 현재 Application 점검은 README의 `lab check`를 따른다.

| 확인 항목 | Vagrant | AWS |
| --- | --- | --- |
| 조회 시각 | 2026-12-05 12:41 KST | 2026-12-05 12:48 KST |
| 노드 Ready | cp1: True / worker1: True / worker2: True | cp1: True / worker1: True / worker2: True |
| Argo CD | Synced / Healthy | Synced / Progressing |
| ServiceAccount | service-resume | service-resume |
| 변경·삭제·Secret 조회 | 검사한 API 권한 모두 no | 검사한 API 권한 모두 no |
| 활성 데이터 PVC | Ceph 3개 Bound | Ceph 3개 Bound |
| Ceph 경고 | 복제 1 및 인증키 호환 경고 | 복제 1 경고 |

AWS는 별도 작업의 재부팅·복구 검증 중이다. 조회 시각의 노드 상태와 Argo CD 상태는 위 표와 같으며, 정상 서비스 완료로 간주하지 않는다. 외부 제출 전 앱 준비 상태와 로그인을 다시 확인해야 한다.

화면 증빙은 별도 제출용 PDF에 포함한다. 실제 이력서가 표시된 화면은 공개 Git 원본에는 넣지 않는다. 비밀번호는 PDF에도 포함하지 않는다.

### 근거

- 사용자 제공 면접 과제: 「기술인터뷰_K8s_2026_수정.pdf」 2~4쪽의 구성·계정·URL·캡처·시행착오 요구.
- Vagrant: [노드 설정](../vagrant/lab.json), [VM 정의](../vagrant/Vagrantfile), [이력서 앱 설정](../gitops/vagrant/resume/resources.yaml), 현재 Bastion의 kubectl 조회.
- AWS: [운영 문서](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/docs/aws.md), [검증 기록](https://github.com/oct28-yjkim/opensourceconsulting_interview/blob/codex/aws-kubespray/docs/aws-verification.md), 생성된 AWS inventory, 인증서 갱신 계정 설정과 현재 Bastion의 kubectl 조회.
- Vagrant의 실제 이력서 화면·로그인 확인 시점은 PDF의 증빙 캡션에 표기한다. AWS는 위 표의 API 조회 결과와 운영·검증 문서를 기준으로 기록했으며, 제출 직전 공인 URL과 로그인을 다시 확인한다.
