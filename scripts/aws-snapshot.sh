#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
git add -u
git add aws gitops/bootstrap gitops/platform gitops/aws vagrant/payload/platform/health.yaml
git diff --cached --check
.venv/bin/python scripts/aws-git-export.py
