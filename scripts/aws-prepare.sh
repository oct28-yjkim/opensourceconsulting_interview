#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p infra scripts config inventory/aws/group_vars docs aws
if ! grep -q '^inventory/aws/hosts.yaml$' .gitignore; then
  printf '\n.tools/\n.cache/\n.venv/\ninfra/.terraform/\n*.tfstate\n*.tfstate.*\n*.tfplan\n*.tfvars\n*.tfvars.json\n!*.tfvars.example\ninventory/aws/hosts.yaml\n' >> .gitignore
fi
chmod +x scripts/*.sh
bash scripts/setup-wsl.sh > .local/setup.log 2>&1
export PATH="$ROOT/.tools/bin:$PATH"
terraform version
.venv/bin/ansible-playbook --version | head -n 3
helm version --short
kubectl version --client
if [ ! -f .local/interview-aws ]; then ssh-keygen -q -t ed25519 -N '' -C interview-aws -f .local/interview-aws; fi
chmod 600 .local/interview-aws
terraform -chdir=infra init -input=false > .local/terraform-init.log 2>&1
terraform -chdir=infra fmt
terraform -chdir=infra validate
echo 'AWS deployment tools and infrastructure syntax prepared.'
