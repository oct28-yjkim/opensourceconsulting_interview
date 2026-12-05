#!/usr/bin/env bash
# 역할: 관리하는 실행 코드 복사와 구형 코드 정리
# 실행: Vagrant의 refresh-payload provisioner
# 입출력·영향: 소스 파일 목록 → /opt/interview 갱신; 비공개 데이터 보존
set -euo pipefail
# Refresh owned code only; preserve Kubespray, the venv, credentials and VM state.
test -d /tmp/interview-payload
install -d -m 755 -o vagrant -g vagrant /opt/interview
cp -a /tmp/interview-payload/. /opt/interview/
# 복사 과정에서 남은 구형 코드만 제거한다. 설치 도구·inventory·개인 이력서는 보존한다.
python3 - <<'PY'
from pathlib import Path
expected = set(Path('/tmp/interview-payload/.source-files').read_text().splitlines())
assert {'cluster.sh', 'platform/install.py', 'resume/publish.py'} <= expected
for root in [Path('/tmp/interview-payload'), Path('/opt/interview')]:
    # The old single-source inventory must not override the new layered sources.
    old_group = root/'inventory/group_vars/k8s_cluster.yml'
    assert old_group.resolve().is_relative_to(root.resolve()) and not old_group.is_symlink()
    old_group.unlink(missing_ok=True)
    files = [p for p in root.iterdir() if p.is_file() and p.suffix in {'.sh', '.py'}]
    for folder in ['platform', 'resume']:
        files.extend(p for p in (root/folder).rglob('*') if p.is_file())
    for path in files:
        relative = path.relative_to(root).as_posix()
        if relative.startswith('resume/content/') or relative in expected:
            continue
        assert path.resolve().is_relative_to(root.resolve()) and not path.is_symlink()
        path.unlink()
PY
for content in /tmp/interview-payload/resume/content /opt/interview/resume/content; do
  if [ -d "$content" ]; then
    chmod 700 "$content"
    find "$content" -maxdepth 1 -type f -exec chmod 600 {} +
  fi
done
chown -R vagrant:vagrant /opt/interview
chmod +x /opt/interview/*.sh
echo 'Payload refreshed; no packages or Kubernetes resources were changed.'
