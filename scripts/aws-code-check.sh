#!/usr/bin/env bash
set -euo pipefail
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
SOURCE=/mnt/c/Users/se4of/Documents/ChatGPT/Interview
cd "$ROOT"
.venv/bin/python "$SOURCE/scripts/aws-stage.py"
cp "$SOURCE/versions.json" versions.json
.venv/bin/python -m compileall -q aws vagrant/payload scripts
.venv/bin/python -m unittest discover -s vagrant/tests -v
.tools/bin/kubectl kustomize gitops/aws/resume > .local/aws-resume-rendered.yaml
.tools/bin/terraform -chdir=infra test
git diff --check
git check-ignore infra/deployment.auto.tfvars.json .local/migration/platform-secrets.json .local/payload/resume/content/resume.pdf inventory/aws/hosts.yaml
python3 - <<'PY'
import pathlib,yaml
root=pathlib.Path('.')
objects=list(yaml.safe_load_all((root/'.local/aws-resume-rendered.yaml').read_text()))
assert len([o for o in objects if o['kind']=='Deployment'])==2
for o in objects:
 if o['kind']=='Deployment':
  assert o['spec']['template']['spec']['automountServiceAccountToken'] is False
assert '192.168.56.' not in (root/'.local/aws-resume-rendered.yaml').read_text()
print('PASS AWS GitOps rendering and private-file Git exclusions.')
PY
git status --short
