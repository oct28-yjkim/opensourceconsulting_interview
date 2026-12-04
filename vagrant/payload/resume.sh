#!/usr/bin/env bash
set -euo pipefail
cd /opt/interview
.venv/bin/python resume/install.py
.venv/bin/python resume/verify.py
