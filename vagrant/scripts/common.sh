#!/usr/bin/env bash
# 역할: VM 기본 패키지와 접속 준비
# 실행: Vagrant가 각 VM에서 root로 호출
# 입출력·영향: 복사된 SSH 공개키 → 패키지·authorized_keys 변경
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=120 update
apt-get -o DPkg::Lock::Timeout=120 install -y python3 ca-certificates curl openssh-server systemd-timesyncd
install -d -m 700 -o vagrant -g vagrant /home/vagrant/.ssh
touch /home/vagrant/.ssh/authorized_keys
if ! grep -qxF "$(cat /tmp/interview-lab.pub)" /home/vagrant/.ssh/authorized_keys; then
  cat /tmp/interview-lab.pub >> /home/vagrant/.ssh/authorized_keys
fi
chown vagrant:vagrant /home/vagrant/.ssh/authorized_keys
chmod 600 /home/vagrant/.ssh/authorized_keys
rm -f /tmp/interview-lab.pub
