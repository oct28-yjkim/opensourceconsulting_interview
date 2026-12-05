#!/usr/bin/env bash
set -euo pipefail
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
test -f .local/github-publish-approved || { echo 'Explicit GitHub publication approval is required.'; exit 1; }
test "$(git remote get-url origin)" = 'https://github.com/oct28-yjkim/opensourceconsulting_interview.git'
cp "$SOURCE/infra/terraform.tfvars.example" infra/
if [ -f scripts/aws-price-summary.py ]; then rm -- scripts/aws-price-summary.py; fi
chmod +x scripts/aws-*.sh scripts/setup-wsl.sh aws/bootstrap-user.sh
python3 - <<'PY'
from pathlib import Path
for path in list(Path('infra').glob('*.tf'))+[Path(p) for p in
    ['infra/terraform.tfvars.example','inventory/aws/group_vars/kube_control_plane.yml','requirements.txt','versions.json']]:
    path.write_text(path.read_text().rstrip()+'\n')
PY
git add .gitignore aws docs/aws-kubespray-plan.md gitops/aws/resume infra/*.tf infra/.terraform.lock.hcl infra/terraform.tfvars.example inventory/aws/group_vars requirements.txt versions.json
git add vagrant/payload/platform/install.py vagrant/payload/platform/verify.py vagrant/payload/resume/check-ceph-disk.py vagrant/payload/resume/common.py vagrant/payload/resume/install.py vagrant/payload/resume/monitoring.py vagrant/payload/resume/storage.py vagrant/payload/resume/verify.py vagrant/payload/verify-lab.py
git add scripts/aws-*.py scripts/aws-*.ps1 scripts/aws-*.sh scripts/setup-wsl.sh
git diff --cached --check
python3 - <<'PY'
import re,subprocess
names=subprocess.check_output(['git','diff','--cached','--name-only'],text=True).splitlines()
assert not any('/.local/' in '/'+n or n.endswith(('.pdf','.dump','.tfstate','.tfvars.json','.key','.pem')) for n in names)
diff=subprocess.check_output(['git','diff','--cached'],text=True)
assert not re.search(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',diff), 'AWS credential detected'
assert not re.search(r'^\+-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----',diff,re.M), 'Private key detected'
print(f'PASS {len(names)} staged code/config files; private runtime files excluded.')
PY
if git var GIT_AUTHOR_IDENT >/dev/null 2>&1; then
  git commit -m 'Add EC2 deployment and AWS runtime overlay'
else
  git -c user.name=Codex -c user.email=codex@localhost commit -m 'Add EC2 deployment and AWS runtime overlay'
fi
GIT_TERMINAL_PROMPT=0 git push -u origin codex/aws-kubespray
