#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=120 install -y git python3-venv python3-pip sshpass rsync
install -m 600 -o vagrant -g vagrant /tmp/interview-lab-private-key /home/vagrant/.ssh/interview-lab
rm -f /tmp/interview-lab-private-key
su - vagrant -c '/opt/interview/setup-kubespray.sh'
