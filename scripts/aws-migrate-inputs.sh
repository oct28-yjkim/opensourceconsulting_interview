#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
test -f .local/migration-approved || { echo 'Explicit DB/authentication migration approval is required.'; exit 1; }
mkdir -p .local/migration
for file in keycloak.dump source-counts.txt platform-secrets.json resume-secrets.json; do
  install -m 600 "$SOURCE/.local/aws-migration/$file" ".local/migration/$file"
done
scp -q -F .local/ssh_config .local/migration/keycloak.dump .local/migration/source-counts.txt bastion:/home/ubuntu/.local/share/interview-lab/web/migration/
scp -q -F .local/ssh_config .local/migration/platform-secrets.json bastion:/home/ubuntu/.local/share/interview-lab/web/secrets.json
scp -q -F .local/ssh_config .local/migration/resume-secrets.json bastion:/home/ubuntu/.local/share/interview-lab/web/resume/secrets.json
ssh -F .local/ssh_config bastion 'chmod 600 /home/ubuntu/.local/share/interview-lab/web/secrets.json /home/ubuntu/.local/share/interview-lab/web/resume/secrets.json /home/ubuntu/.local/share/interview-lab/web/migration/*'
echo 'Approved DB backup and authentication state transferred privately to the AWS management host.'
