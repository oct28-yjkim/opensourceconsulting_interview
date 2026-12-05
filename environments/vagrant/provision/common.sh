#!/usr/bin/env bash
# 역할: VM 기본 패키지와 접속 준비
# 실행: Vagrant가 각 VM에서 root로 호출
# 입출력·영향: 복사된 SSH 공개키 → 패키지·authorized_keys 변경
set -euo pipefail
# Windows Hyper-V와 VirtualBox를 함께 쓰는 WSL 호스트에서 TSC 부팅 멈춤을 피한다.
# 1 CPU로 부팅한 동안 시간원을 준비하고, up이 끝나면 나머지 CPU를 연결한다.
if [[ "${INTERVIEW_WSL:-0}" == 1 ]]; then
  printf '%s\n' 'GRUB_CMDLINE_LINUX_DEFAULT="clocksource=acpi_pm"' > /etc/default/grub.d/99-interview-clock.cfg
  update-grub
  printf acpi_pm > /sys/devices/system/clocksource/clocksource0/current_clocksource
fi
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
