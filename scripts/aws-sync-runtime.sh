#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
.venv/bin/python scripts/aws-stage.py
rsync -az -e "ssh -F $ROOT/.local/ssh_config" .local/payload/ bastion:/opt/interview/
ssh -F .local/ssh_config bastion 'python3 /opt/interview/aws/cleanup-runtime.py'
echo 'AWS runtime source synchronized; existing credential state retained.'
