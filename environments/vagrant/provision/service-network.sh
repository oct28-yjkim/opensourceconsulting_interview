#!/usr/bin/env bash
# A dedicated service NIC accepts ARP, VIP HTTPS, and replies to local VIP clients.
# netdev ingress filters run before the IP stack; do not flush Kubernetes rules.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
command -v nft >/dev/null || apt-get -o DPkg::Lock::Timeout=120 install -y nftables
command -v tcpdump >/dev/null || apt-get -o DPkg::Lock::Timeout=120 install -y tcpdump
iface="$(ip -j -4 address show | python3 -c 'import json,os,sys; print(next(n["ifname"] for n in json.load(sys.stdin) if any(a.get("local")==os.environ["SERVICE_IP"] for a in n.get("addr_info",[]))))')"
[[ "$iface" == eth2 && "$SERVICE_VIP" == 192.168.57.100 ]] || { echo 'Unexpected service NIC/VIP'; exit 1; }
install -d -m 755 /etc/interview-lab
cat > /etc/interview-lab/service-network.nft <<EOF
table netdev interview_service_guard {
  chain service_in {
    type filter hook ingress device "$iface" priority -500; policy drop;
    ether type arp accept
    ip daddr $SERVICE_VIP tcp dport 443 counter accept
    ip saddr $SERVICE_VIP ip daddr $SERVICE_IP tcp sport 443 tcp dport 32768-65535 tcp flags & (ack | rst) != 0 counter accept
    counter drop
  }
  chain node_in {
    type filter hook ingress device "eth1" priority -500; policy accept;
    ip daddr $SERVICE_VIP counter drop
    tcp dport { 8443, 30000-32767 } counter drop
  }
}
EOF
cat > /etc/systemd/system/interview-service-network.service <<'EOF'
[Unit]
Description=Interview lab dedicated service NIC ingress policy
Wants=network-online.target
After=network-online.target
Before=kubelet.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStartPre=-/usr/sbin/nft delete table netdev interview_service_guard
ExecStart=/usr/sbin/nft -f /etc/interview-lab/service-network.nft
[Install]
WantedBy=multi-user.target
EOF
nft -c -f /etc/interview-lab/service-network.nft
systemctl daemon-reload
systemctl enable interview-service-network.service
systemctl restart interview-service-network.service
echo "Service NIC policy ready: $iface, HTTPS VIP $SERVICE_VIP"
