#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT=/home/yjkim/work/opensourceconsulting_interview-aws
cd "$ROOT"
export PATH="$ROOT/.tools/bin:$PATH"
test -s .local/aws.tfplan
test -s .local/image-preflight/images.json
terraform -chdir=infra apply -input=false ../.local/aws.tfplan > .local/terraform-apply.log 2>&1 || { tail -n 50 .local/terraform-apply.log; exit 1; }
terraform -chdir=infra output -json > .local/terraform-output.json
python3 - <<'PY'
import json,pathlib
d=json.loads(pathlib.Path('.local/terraform-output.json').read_text())['lab']['value']
for name,node in d['nodes'].items():
 print(name,node['instance_id'],node['private_ip'],node['public_ip'])
print('Ceph EBS:',d['volumes']['ceph'])
pathlib.Path('.local/instance-ids').write_text(' '.join(n['instance_id'] for n in d['nodes'].values()))
PY
read -ra ids < .local/instance-ids || true
aws ec2 wait instance-status-ok --instance-ids "${ids[@]}"
echo 'PASS all four EC2 instances passed AWS status checks.'
