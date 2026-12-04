#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=120 install -y git python3-venv python3-pip sshpass rsync
install -d -m 755 -o vagrant -g vagrant /opt/interview
cp -a /tmp/interview-payload/. /opt/interview/
for content in /tmp/interview-payload/resume/content /opt/interview/resume/content; do
  if [ -d "$content" ]; then
    chmod 700 "$content"
    find "$content" -maxdepth 1 -type f -exec chmod 600 {} +
  fi
done
install -m 600 -o vagrant -g vagrant /tmp/interview-lab-private-key /home/vagrant/.ssh/interview-lab
rm -f /tmp/interview-lab-private-key
chown -R vagrant:vagrant /opt/interview
chmod +x /opt/interview/*.sh
su - vagrant -c '/opt/interview/setup-kubespray.sh'
