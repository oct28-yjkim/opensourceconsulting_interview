#!/usr/bin/env bash
# 역할: Bastion 설치 도구 준비
# 실행: Vagrant가 Bastion에서 root로 호출
# 입출력·영향: 전용 SSH 키·소스 → 키 설치·패키지 설치·setup-kubespray 호출
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=120 install -y git python3-venv python3-pip sshpass rsync
install -m 600 -o vagrant -g vagrant /tmp/interview-lab-private-key /home/vagrant/.ssh/interview-lab
rm -f /tmp/interview-lab-private-key
su - vagrant -c '/opt/interview/setup-kubespray.sh'
