#!/usr/bin/env bash
# 역할: 소스·렌더링·테스트 검사
# 실행: 도구·inventory·Terraform 출력이 준비된 WSL
# 입출력·영향: 소스 → payload 갱신·Python 테스트·Terraform mock test·Git 제외 검사; 시스템 Python에도 yaml 필요
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
.venv/bin/python scripts/aws-stage.py
.venv/bin/python -m compileall -q aws vagrant/payload scripts
.venv/bin/python -m unittest discover -s aws/tests -v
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
