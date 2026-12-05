#!/usr/bin/env bash
# 역할: 지정 워커의 계획 재부팅
# 실행: AWS 인증된 WSL, worker1 또는 worker2 인수
# 입출력·영향: instance ID → drain·RBD 해제·재부팅·uncordon·검사; 서비스 중단 가능
# Planned reboot for this non-HA lab. Requires AWS credentials only on the PC.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
node="${1:?Specify worker1 or worker2}"
case "$node" in worker1|worker2) ;; *) exit 2;; esac
account="$(aws sts get-caller-identity --query Account --output text)"
expected="$(python3 -c 'import json; print(json.load(open(".local/aws/deployment.auto.tfvars.json"))["aws_account_id"])')"
test "$account" = "$expected"
instance="$(python3 -c 'import json,sys; print(json.load(open(".local/aws/terraform-output.json"))["lab"]["value"]["nodes"][sys.argv[1]]["instance_id"])' "$node")"
old="$(ssh -F .local/aws/ssh_config "$node" cat /proc/sys/kernel/random/boot_id)"
test "${#old}" -eq 36
ssh -F .local/aws/ssh_config bastion "/home/ubuntu/.local/bin/kubectl drain $node --ignore-daemonsets --delete-emptydir-data --disable-eviction --timeout=240s"
unmounted=no
for attempt in $(seq 1 30); do
  mounts="$(ssh -F .local/aws/ssh_config "$node" findmnt -rn -o SOURCE)"
  if ! printf '%s\n' "$mounts" | grep -q '^/dev/rbd'; then unmounted=yes; break; fi
  sleep 2
done
test "$unmounted" = yes || { echo 'RBD filesystems remain mounted; reboot cancelled. Inspect and uncordon the node.'; exit 1; }
echo "Drained $node; requesting an EC2 reboot."
aws ec2 reboot-instances --instance-ids "$instance"
new=''
for attempt in $(seq 1 90); do
  sleep 5
  new="$(ssh -o ConnectTimeout=3 -F .local/aws/ssh_config "$node" cat /proc/sys/kernel/random/boot_id 2>/dev/null || true)"
  if [ "${#new}" -eq 36 ] && [ "$old" != "$new" ]; then break; fi
done
test "${#new}" -eq 36 && test "$old" != "$new"
printf '%s old_boot_id=%s new_boot_id=%s\n' "$node" "$old" "$new" > ".local/aws/reboot-$node.txt"
ssh -F .local/aws/ssh_config bastion "/home/ubuntu/.local/bin/kubectl uncordon $node"
ssh -F .local/aws/ssh_config bastion '/opt/interview/.venv/bin/python /opt/interview/verify-lab.py --stage all --deep --wait 600'
echo "PASS $node rebooted and all AWS workloads recovered"
