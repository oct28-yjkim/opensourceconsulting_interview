#!/usr/bin/env bash
set -euo pipefail
# Ubuntu 24.04 Vagrant guests need synchronized clocks for TLS and OIDC tokens.
install -d -m 755 /etc/systemd/timesyncd.conf.d
cat > /etc/systemd/timesyncd.conf.d/interview-lab.conf <<'EOF'
[Time]
NTP=ntp.ubuntu.com time.cloudflare.com
PollIntervalMinSec=32
PollIntervalMaxSec=64
EOF
timedatectl set-ntp true
systemctl enable --now systemd-timesyncd.service
systemctl restart systemd-timesyncd.service
for attempt in $(seq 1 45); do
  if [ "$(timedatectl show -p NTPSynchronized --value)" = yes ]; then
    printf '%s: NTP synchronized, UTC %s\n' "$(hostname)" "$(date -u +%FT%TZ)"
    exit 0
  fi
  sleep 2
done
timedatectl timesync-status || true
echo 'NTP synchronization failed; check DNS and outbound UDP 123.' >&2
exit 1
