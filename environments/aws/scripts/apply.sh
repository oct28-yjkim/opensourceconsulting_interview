#!/usr/bin/env bash
# 역할: 검토한 AWS 생성 계획 적용
# 실행: AWS 인증된 WSL, 계획 검토 후
# 입출력·영향: .local/aws/terraform.tfplan·이미지 검사 결과 → 유료 EC2/EBS/네트워크 생성·Terraform 출력
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
export PATH="$ROOT/.tools/bin:$PATH"
test -s .local/aws/terraform.tfplan
test -s .local/aws/image-preflight/images.json
terraform -chdir=environments/aws/terraform apply -input=false ../../../.local/aws/terraform.tfplan > .local/aws/terraform-apply.log 2>&1 || { tail -n 50 .local/aws/terraform-apply.log; exit 1; }
terraform -chdir=environments/aws/terraform output -json > .local/aws/terraform-output.json
python3 - <<'PY'
import json,pathlib
d=json.loads(pathlib.Path('.local/aws/terraform-output.json').read_text())['lab']['value']
for name,node in d['nodes'].items():
 print(name,node['instance_id'],node['private_ip'],node['public_ip'])
print('Ceph EBS:',d['volumes']['ceph'])
pathlib.Path('.local/aws/instance-ids').write_text(' '.join(n['instance_id'] for n in d['nodes'].values()))
PY
read -ra ids < .local/aws/instance-ids || true
aws ec2 wait instance-status-ok --instance-ids "${ids[@]}"
echo 'PASS all four EC2 instances passed AWS status checks.'
