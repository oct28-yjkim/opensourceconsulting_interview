#!/usr/bin/env bash
# 역할: 설치·검사·접속 명령 분기
# 실행: AWS 체크아웃의 WSL
# 입출력·영향: ssh_config·명령 인수 → 원격 bootstrap/게시/검사 또는 로컬 SSH 터널
# Operational entry point for the deployed AWS cluster. No AWS API key is sent to EC2.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
test -f .local/aws/ssh_config || { echo 'Render the AWS inventory first.'; exit 1; }
run_python() {
  local remote_command='/opt/interview/.venv/bin/python'
  local argument
  for argument in "$@"; do printf -v remote_command '%s %q' "$remote_command" "$argument"; done
  ssh -F .local/aws/ssh_config bastion "$remote_command"
}
case "${1:-help}" in
  access)
    mkdir -p .local/aws/access
    scp -q -F .local/aws/ssh_config bastion:/home/ubuntu/.local/share/interview-lab/web/web-access.json .local/aws/access/web-access.json
    chmod 600 .local/aws/access/web-access.json
    echo 'Access details: .local/aws/access/web-access.json (passwords are not printed)'
    ;;
  status)
    ssh -F .local/aws/ssh_config bastion '/home/ubuntu/.local/bin/kubectl get nodes -o wide; /home/ubuntu/.local/bin/kubectl get pods -A'
    ;;
  ssh) exec ssh -F .local/aws/ssh_config "${2:-bastion}" "${@:3}" ;;
  certificates-staging) run_python /opt/interview/aws/certificates.py --staging ;;
  certificates) run_python /opt/interview/aws/certificates.py ;;
  certificates-renew-test) run_python /opt/interview/aws/certificates.py --force-renewal ;;
  bootstrap|platform)
    run_python /opt/interview/platform/install.py
    run_python /opt/interview/verify-lab.py --stage all --deep --wait 600
    ;;
  resume-publish) run_python /opt/interview/resume/publish.py --replace ;;
  monitoring) run_python /opt/interview/resume/monitoring.py --verify-only ;;
  verify)
    if [ "${2:-}" = --deep ]; then
      run_python /opt/interview/verify-lab.py --stage all --deep
    elif [ -z "${2:-}" ]; then
      run_python /opt/interview/verify-lab.py --stage all
    else
      echo 'Usage: environments/aws/scripts/lab.sh verify [--deep]'; exit 2
    fi
    ;;
  ceph-tunnel)
    exec ssh -F .local/aws/ssh_config -L 127.0.0.1:17000:127.0.0.1:17000 bastion '/home/ubuntu/.local/bin/kubectl -n rook-ceph port-forward svc/rook-ceph-mgr-dashboard 17000:7000 --address=127.0.0.1'
    ;;
  keycloak-tunnel)
    exec ssh -F .local/aws/ssh_config -L 127.0.0.1:18081:127.0.0.1:18081 bastion '/home/ubuntu/.local/bin/kubectl -n keycloak port-forward svc/keycloak 18081:8080 --address=127.0.0.1'
    ;;
  *) echo 'Usage: environments/aws/scripts/lab.sh {status|ssh|bootstrap|certificates-staging|certificates|resume-publish|monitoring|verify [--deep]|ceph-tunnel|keycloak-tunnel}' ;;
esac
