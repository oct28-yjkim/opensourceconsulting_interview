#!/usr/bin/env bash
set -euo pipefail
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
test -f .local/github-publish-approved
.venv/bin/python "$SOURCE/scripts/aws-stage.py"
cp "$SOURCE/infra/terraform.tfvars.example" infra/
if [ -f scripts/aws-price-summary.py ]; then rm -- scripts/aws-price-summary.py; fi
python3 - <<'PY'
from pathlib import Path
paths=list(Path('infra').glob('*.tf'))+list(Path('inventory/aws/group_vars').glob('*.yml'))
paths += [Path(p) for p in ['infra/terraform.tfvars.example','requirements.txt','versions.json','docs/aws-kubespray-plan.md']]
for path in paths:
    path.write_text(path.read_text().rstrip()+'\n')
    path.chmod(0o644)
PY
git add .gitignore README.md aws docs/aws*.md gitops/aws/resume infra/*.tf infra/tests infra/.terraform.lock.hcl infra/terraform.tfvars.example inventory/aws/group_vars requirements.txt versions.json
git add vagrant/payload/platform/install.py vagrant/payload/platform/verify.py vagrant/payload/resume/check-ceph-disk.py vagrant/payload/resume/common.py vagrant/payload/resume/install.py vagrant/payload/resume/monitoring.py vagrant/payload/resume/storage.py vagrant/payload/resume/verify.py vagrant/payload/verify-lab.py
git add scripts/aws-*.py scripts/aws-*.ps1 scripts/aws-*.sh scripts/setup-wsl.sh
git diff --cached --check
.venv/bin/python scripts/aws-git-export.py
