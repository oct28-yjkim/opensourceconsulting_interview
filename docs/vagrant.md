# Vagrant 설치·점검·종료 절차

실행 위치는 **Windows PowerShell**이다. Windows Vagrant가 VirtualBox를 제어하고, Ansible·Kubespray·kubectl은 Bastion에서 실행한다. WSL은 소스 저장소를 보관한다. [구성도와 접속 정보](platform.md), [제출 검증 결과](verification.md)를 함께 참고한다.

## 사전 준비

- 검증한 PC 도구: Windows Vagrant 2.4.9, VirtualBox 7.2.22, Windows OpenSSH. Extension Pack은 필요하지 않다.
- VM 4대에 총 19GiB를 배정한다. 검증 PC의 물리 메모리는 32GiB다. 새 환경은 VM 이미지와 디스크를 위해 약 80GiB 이상의 여유 공간을 권장한다.
- 인터넷으로 box·패키지·컨테이너 이미지·Git 저장소를 내려받을 수 있어야 한다. 노드의 NTP 동기화도 필요하다.
- VM 주소 `192.168.56.5`, `.10`, `.11`, `.12`와 Pod/Service 대역이 기존 네트워크와 충돌하지 않아야 한다. Cilium 대역은 `kubespray/group_vars/k8s_cluster.yml`에서 확인한다.
- 호스트 포트 18080·18443을 사용한다. 기존 실습 VM이 이미 포트를 사용 중인 경우 `check`가 해당 VM의 PID를 대조한다.
- Git 저장소는 WSL Linux 파일시스템에 둔다. Windows 실행 파일·키·VM 상태는 `%LOCALAPPDATA%\InterviewLab\vagrant`에서 관리한다. 이 두 폴더를 합치지 않는다.

WSL Bash에서 Windows PowerShell 예제를 그대로 실행하지 않는다. WSL·Hyper-V·보안 설정은 스크립트가 변경하지 않는다.

## 공통 명령

현재 PC에서 아래를 한 번 정의한다. 다른 PC에서는 `$lab`을 자신의 체크아웃 경로로 바꾼다. `ExecutionPolicy Bypass`는 해당 PowerShell 프로세스에만 적용한다.

```powershell
$lab = '\\wsl.localhost\Ubuntu\home\yjkim\work\opensourceconsulting_interview\vagrant\lab.ps1'
function Invoke-Lab {
    param([Parameter(Mandatory=$true)][string]$Action)
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab $Action
    if ($LASTEXITCODE -ne 0) { throw "Lab 단계 실패: $Action" }
}
Invoke-Lab help
```

`Invoke-Lab`은 아래의 단일 명령을 짧게 실행하는 보조 함수다. 옵션이 있는 `verify`는 전체 PowerShell 명령으로 표시한다.

## 새 환경 설치

각 행의 완료 조건을 확인한 다음 단계로 진행한다. `verify -Stage …` 명령은 아래 확인 예제와 같은 형식으로 사용한다.

| 순서 | 설치 명령 | 완료 조건·확인 명령 | 실패 시 확인 |
|---|---|---|---|
| 1 | `Invoke-Lab check` | 필수 도구·소스·주소·사양·포트 검사 PASS, 종료 코드 0 | 도구 설치, 경로, 포트 소유자, 메모리·디스크 경고 |
| 2 | `Invoke-Lab validate` | Vagrant configuration valid. 코드 staging·전용 SSH 키 생성 포함 | `lab.json`, Vagrantfile, VirtualBox provider |
| 3 | `Invoke-Lab up` | `Invoke-Lab status`: VM 4대 running. `Invoke-Lab ssh`: Bastion 접속 | 해당 VM의 SSH·host-only 네트워크·NTP |
| 4 | `Invoke-Lab cluster` | 노드 3대 Ready, `verify -Stage cluster` PASS | Kubespray 실패 작업, Cilium·CoreDNS |
| 5 | `Invoke-Lab smoke` | 내부 HTTP와 Windows 18080에서 `interview-lab gateway works` | `lab-smoke` Gateway·HTTPRoute·Service·Worker 2 Pod |
| 6 | `Invoke-Lab storage` | `verify -Stage storage` PASS: Ceph·pool·CSI 준비 | OSD 장치 식별, Ceph 이벤트, CSI Pod |
| 7 | `Invoke-Lab platform` | `verify -Stage platform -Deep` PASS: Ceph PG·HTTPS·Argo CD SSO | PVC·Pod, NTP, TLS·OIDC |
| 8 | `Invoke-Lab resume` | `verify -Stage resume -Deep` PASS: 이력서·로그인·권한·GitOps | 콘텐츠 원본, Keycloak client, Application 상태 |
| 9 | `Invoke-Lab monitoring` | `verify -Stage monitoring -Deep` PASS: 수집 3개·그래프 | Prometheus Pod/PVC, Dashboard API 주소 |
| 10 | 아래 전체 검증 | 모든 단계 PASS, 기존 경고는 WARN으로 표시 | 실패 단계의 Inspect 안내부터 확인 |

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage cluster -WaitSeconds 300
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all -Deep
```

`storage`는 Ceph만, `platform`은 PG·Keycloak·Argo CD·TLS만, `resume`은 이력서 인증·콘텐츠·GitOps만, `monitoring`은 Prometheus만 설치한다. 선행 단계가 준비되지 않으면 적용 전에 중단한다. 최초 설치에서 `resume`이 Prometheus를 기다리지는 않으며, 최종 `all` 검증에서는 모니터링도 필수다.

`deploy`는 `validate → up → cluster → smoke`만 묶은 편의 명령이다. 사용했다면 6단계부터 계속한다. `stage`는 설정 복사를 직접 수행할 때 쓰며 새 설치의 별도 필수 단계가 아니다.

## 기존 환경 부팅·확인

```powershell
Invoke-Lab status
# 꺼져 있을 때만 실행
Invoke-Lab up
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all -WaitSeconds 300
# 기능까지 확인할 때 실행
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all -Deep
```

`status`는 VM 상태, `verify`는 Kubernetes 서비스 상태를 확인한다. 부팅 직후에는 준비 시간이 필요하므로 `-WaitSeconds`를 사용한다. 대기 시간은 각 단계에 적용되며 API 요청 한 번의 timeout이 추가될 수 있다.

| 검증 옵션 | 수행 내용 | 변경 범위 |
|---|---|---|
| `verify -Stage all` | 노드·workload·Ceph·PVC·Gateway/Route·GitOps 상태 | Kubernetes 조회만 수행 |
| `verify -Stage platform -Deep` | 상태 확인 + 관리자·Argo CD OIDC 로그인 | 로그인 세션 생성 |
| `verify -Stage resume -Deep` | 상태 확인 + HTML/PDF 해시·로그아웃·쓰기 거부·권한·우회 차단 | 로그인·거부 검사 요청, 임시 검사 Job 생성/삭제 |
| `verify -Stage monitoring -Deep` | 상태 확인 + Ceph Dashboard 수집·그래프 API | Dashboard 로그인·조회 |
| `verify -Stage all -Deep` | 위 전체 기능 검사 | 설치·PG 재시작 없음 |

`cluster`·`storage`의 `-Deep`은 상태 검사와 같다. 실제 RBD 파일 열람과 DB 계정 유지 확인은 `platform`·`resume` 기능 검사에서 수행한다. Pod 재시작을 통한 영속성 검증은 별도 유지보수 작업이다.

## 코드 갱신과 개별 재적용

Git 변경을 받은 뒤 다음 명령으로 코드만 갱신한다.

```powershell
Invoke-Lab sync
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $lab verify -Stage all
```

`sync`는 Windows runtime과 Bastion payload를 갱신하고 폐기 목록의 정확한 파일만 제거한다. 패키지 설치·Kubernetes 리소스 적용은 하지 않는다. `verify` 자체는 코드 동기화나 provisioning을 수행하지 않으므로 새 검증기를 배포할 때 먼저 `sync`한다.

설정 변경은 해당 설치 명령만 실행한다. 플랫폼·이력서·모니터링 명령은 적용 전에 최신 payload를 동기화한다. `cluster`는 Kubespray 환경 준비까지 수행한다. 오류가 났다고 모든 설치 단계를 반복하거나 데이터를 초기화하지 않는다.

- 이력서 교체: [비공개 HTML·PDF 게시](resume.md#콘텐츠-교체)의 `resume-publish`.
- 과거 local PG 이전: [완료된 이전 기록](postgres-ceph.md)의 `pg-ceph`. 새 환경에는 필요 없다.
- 계정·인증서 관리: [플랫폼 문서](platform.md).

## 진단과 정상 종료

```powershell
Invoke-Lab ssh
```

Bastion에서 상태를 읽는 예제:

```bash
export PATH="$HOME/.local/bin:$PATH"
kubectl get nodes -o wide
kubectl -n kube-system get pods
kubectl -n rook-ceph get cephcluster,cephblockpool,pods
kubectl -n keycloak get pods,pvc
kubectl -n resume get pods,pvc
kubectl -n argocd get application resume
kubectl get gateway,httproute -A
```

명령 실패 시 종료 코드가 0이 아니며 검증기는 실패 단계와 진단 명령을 출력한다. Ceph의 알려진 실습 경고는 출력한 뒤 허용하지만 새로운 경고·`HEALTH_ERR`는 실패한다. [경고 사유](resume.md#ceph-구성과-경고)를 확인한다.

Bastion에서 `exit`한 뒤 Windows에서 정상 종료한다.

```powershell
Invoke-Lab halt
```

`destroy`는 VM과 Vagrant 데이터 디스크를 삭제한다. 코드 정리나 평소 종료에는 사용하지 않는다. `smoke` 리소스는 재진단을 위해 `lab-smoke` namespace에 유지하며, 실제 이력서의 HTTPS 경로와 분리되어 있다.

## 설정 검사와 검증 범위

WSL에서 필요한 테스트 의존성을 별도 가상환경에 설치한 뒤 실행한다.

```bash
cd ~/work/opensourceconsulting_interview
python3 -m venv .venv
.venv/bin/pip install -r vagrant/tests/requirements.txt
.venv/bin/python -m unittest discover -s vagrant/tests -v
```

이 검사는 구성 일관성과 검증기의 실패 처리를 확인한다. 실제 설치 성공은 `verify`·기능 검사와 별도로 판단한다. 최초 구축의 부분 실패·복구는 [구축 기록](history/2026-12-bootstrap.md), 이번 코드의 실행 결과는 [제출 검증 결과](verification.md)에 기록한다.
