#!/usr/bin/env bash
# Operational entry point for the deployed AWS cluster. No AWS API key is sent to EC2.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
test -f .local/ssh_config || { echo 'Render the AWS inventory first.'; exit 1; }
run_python() {
  local remote_command='/opt/interview/.venv/bin/python'
  local argument
  for argument in "$@"; do printf -v remote_command '%s %q' "$remote_command" "$argument"; done
  ssh -F .local/ssh_config bastion "$remote_command"
}
case "${1:-help}" in
  status)
    ssh -F .local/ssh_config bastion '/home/ubuntu/.local/bin/kubectl get nodes -o wide; /home/ubuntu/.local/bin/kubectl get pods -A'
    ;;
  ssh) exec ssh -F .local/ssh_config bastion ;;
  storage) run_python /opt/interview/resume/storage.py ;;
  certificates-staging) run_python /opt/interview/aws/certificates.py --staging ;;
  certificates) run_python /opt/interview/aws/certificates.py ;;
  certificates-renew-test) run_python /opt/interview/aws/certificates.py --force-renewal ;;
  platform)
    if [ ! -f .local/migration-approved ] && [ ! -f .local/fresh-identity-approved ]; then
      echo 'Choose approved existing-account migration or a fresh identity environment first.'
      exit 1
    fi
    run_python /opt/interview/platform/install.py
    run_python /opt/interview/platform/verify.py
    ;;
  resume) run_python /opt/interview/resume/install.py; run_python /opt/interview/resume/verify.py ;;
  monitoring) run_python /opt/interview/resume/monitoring.py ;;
  verify)
    if [ "${2:-}" = --deep ]; then
      run_python /opt/interview/verify-lab.py --stage all --deep
    elif [ -z "${2:-}" ]; then
      run_python /opt/interview/verify-lab.py --stage all
    else
      echo 'Usage: scripts/aws-lab.sh verify [--deep]'; exit 2
    fi
    ;;
  ceph-tunnel)
    exec ssh -F .local/ssh_config -L 127.0.0.1:17000:127.0.0.1:17000 bastion '/home/ubuntu/.local/bin/kubectl -n rook-ceph port-forward svc/rook-ceph-mgr-dashboard 17000:7000 --address=127.0.0.1'
    ;;
  keycloak-tunnel)
    exec ssh -F .local/ssh_config -L 127.0.0.1:18081:127.0.0.1:18081 bastion '/home/ubuntu/.local/bin/kubectl -n keycloak port-forward svc/keycloak 18081:8080 --address=127.0.0.1'
    ;;
  *) echo 'Usage: scripts/aws-lab.sh {status|ssh|storage|certificates-staging|certificates|platform|resume|monitoring|verify [--deep]|ceph-tunnel|keycloak-tunnel}' ;;
esac
