#!/usr/bin/env bash
# 역할: 도구·키·Terraform 초기화
# 실행: WSL, preflight 다음
# 입출력·영향: versions.json·Terraform 코드 → .venv·.tools·SSH 키·Terraform init/validate
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
mkdir -p .local/aws
bash scripts/setup.sh > .local/aws/setup.log 2>&1
export PATH="$ROOT/.tools/bin:$PATH"
terraform version
.venv/bin/ansible-playbook --version | head -n 3
helm version --short
kubectl version --client
if [ ! -f .local/aws/interview-aws ]; then ssh-keygen -q -t ed25519 -N '' -C interview-aws -f .local/aws/interview-aws; fi
chmod 600 .local/aws/interview-aws
terraform -chdir=environments/aws/terraform init -input=false > .local/aws/terraform-init.log 2>&1
terraform -chdir=environments/aws/terraform validate
echo 'AWS deployment tools and infrastructure syntax prepared.'
