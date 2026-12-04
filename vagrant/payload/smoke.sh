#!/usr/bin/env bash
set -euo pipefail
export PATH="/home/vagrant/.local/bin:$PATH"
cd /opt/interview
kubectl apply -f smoke.yaml
kubectl -n lab-smoke rollout status deployment/hello --timeout=180s
kubectl -n lab-smoke wait gateway/local --for=condition=Programmed --timeout=180s
EDGE_IP="$(python3 -c 'import json;print(json.load(open("lab.json"))["nodes"]["worker1"]["ip"])')"
# HTTPRoute reconciliation may finish after Gateway Programmed.
for attempt in $(seq 1 30); do
  if curl --fail --silent "http://$EDGE_IP:8080/" | grep -q 'interview-lab gateway works'; then
    echo 'PASS: Gateway -> Service -> Pod on worker2'
    exit 0
  fi
  sleep 2
done
echo 'Gateway request failed.' >&2
kubectl -n lab-smoke get gateway,httproute,pods -o wide
exit 1
