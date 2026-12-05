#!/usr/bin/env bash
set -euo pipefail
# Refresh owned code only; preserve Kubespray, the venv, credentials and VM state.
test -d /tmp/interview-payload
install -d -m 755 -o vagrant -g vagrant /opt/interview
for base in /tmp/interview-payload /opt/interview; do
  # Exact retired files only. Never recursively synchronize deletion.
  rm -f -- "$base/platform/prepare-storage.py" "$base/haproxy.cfg"
done
cp -a /tmp/interview-payload/. /opt/interview/
for content in /tmp/interview-payload/resume/content /opt/interview/resume/content; do
  if [ -d "$content" ]; then
    chmod 700 "$content"
    find "$content" -maxdepth 1 -type f -exec chmod 600 {} +
  fi
done
chown -R vagrant:vagrant /opt/interview
chmod +x /opt/interview/*.sh
echo 'Payload refreshed; no packages or Kubernetes resources were changed.'
