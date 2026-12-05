#!/usr/bin/env bash
set -euo pipefail
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
.venv/bin/python "$SOURCE/scripts/aws-stage.py"
rsync -az -e "ssh -F $ROOT/.local/ssh_config" .local/payload/ bastion:/opt/interview/
echo 'AWS runtime source synchronized; existing credential state retained.'
