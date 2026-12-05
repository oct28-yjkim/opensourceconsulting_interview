#!/usr/bin/env bash
# 로컬 소스 검사: 실제 VM·EC2·Kubernetes 리소스는 변경하지 않는다.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
test -x .venv/bin/python && test -x .tools/bin/helm || { echo 'Run prepare first.'; exit 1; }
while IFS= read -r -d '' file; do bash -n "$file"; done < <(find scripts common environments -name '*.sh' -print0)
.venv/bin/python - <<'PY'
import ast,pathlib
for folder in ['scripts','common','environments','tests']:
    for path in pathlib.Path(folder).rglob('*.py'):
        if '.terraform' not in path.parts:
            ast.parse(path.read_text(), filename=str(path))
print('PASS Bash/Python syntax')
PY
.venv/bin/python -m unittest discover -s tests -v
for environment in vagrant aws; do
  .venv/bin/ansible-playbook -i common/inventory/hosts.yml -i "environments/$environment/inventory/hosts.yml" \
    tests/inventory.yml -e "lab_environment=$environment"
done
# Use an isolated provider cache so Vagrant-only fresh checkouts need no AWS state.
export TF_DATA_DIR="$ROOT/.cache/terraform-check"
mkdir -p "$TF_DATA_DIR"
.tools/bin/terraform -chdir=environments/aws/terraform init -backend=false -input=false > "$TF_DATA_DIR/init.log"
.tools/bin/terraform -chdir=environments/aws/terraform fmt -check
.tools/bin/terraform -chdir=environments/aws/terraform validate
.tools/bin/terraform -chdir=environments/aws/terraform test
git diff --check
git check-ignore .local/aws/terraform.tfstate .local/vagrant/resume-content/resume.pdf >/dev/null
echo 'PASS local source, environment layering, GitOps data contracts and Terraform mock tests'
