#!/usr/bin/env bash
# 실행 창구: WSL/Linux 저장소 루트에서 ./scripts/lab.sh 환경 명령
# VM·클라우드 작업은 해당 환경으로 보내고 생성물은 .local/환경에만 저장한다.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$ROOT/.tools/bin:$PATH"
cd "$ROOT"
environment="${1:-help}"
action="${2:-help}"
if (( $# >= 2 )); then shift 2; else set --; fi
case "$environment:$action" in
  help:*|vagrant:help|aws:help)
    cat <<'HELP'
Usage: ./scripts/lab.sh {vagrant|aws} COMMAND [ARGS]
  Common: prepare, cluster, bootstrap, sync, publish, check [--deep], status, ssh, access
  Vagrant: up, reload [worker1 worker2], halt, destroy --confirm-lab, trust-ca
  AWS: preflight, images, plan, apply, runtime, audit, external-check,
       ceph-tunnel, keycloak-tunnel, certificates, certificates-staging,
       certificates-renew-test, maintenance NODE, recover-cni, console
  Local validation: ./scripts/lab.sh check
HELP
    ;;
  vagrant:adopt|aws:adopt) exec python3 scripts/adopt.py "$environment" "$@" ;;
  check:*) exec bash scripts/check.sh ;;
  vagrant:*) exec bash environments/vagrant/run.sh "$action" "$@" ;;
  aws:*)
    mkdir -p .local/aws
    case "$action" in
      prepare|preflight|plan|apply|cluster|runtime|audit|maintenance|recover-cni|console|management-prepare)
        exec bash "environments/aws/scripts/$action.sh" "$@" ;;
      images|external-check)
        exec .venv/bin/python "environments/aws/scripts/$action.py" "$@" ;;
      sync) exec bash environments/aws/scripts/sync-runtime.sh "$@" ;;
      check) exec bash environments/aws/scripts/lab.sh verify "$@" ;;
      publish)
        bash environments/aws/scripts/sync-runtime.sh
        exec bash environments/aws/scripts/lab.sh resume-publish "$@" ;;
      bootstrap)
        bash environments/aws/scripts/sync-runtime.sh
        bash environments/aws/scripts/lab.sh bootstrap "$@"
        exec bash environments/aws/scripts/lab.sh access ;;
      status|ssh|access|monitoring|ceph-tunnel|keycloak-tunnel|certificates|certificates-staging|certificates-renew-test)
        exec bash environments/aws/scripts/lab.sh "$action" "$@" ;;
      *) echo "Unknown AWS command: $action" >&2; exit 2 ;;
    esac ;;
  *) echo "Unknown environment: $environment" >&2; exit 2 ;;
esac
