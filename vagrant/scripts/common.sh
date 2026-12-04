#!/usr/bin/env bash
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
