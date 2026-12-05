#!/usr/bin/env bash
# 역할: 새 환경 생성 계획 작성
# 실행: AWS 인증된 WSL/Linux, preflight·prepare 후
# 입출력·영향: preflight·관리자 IP·공개키 → tfvars와 .local/aws/terraform.tfplan; 기존 환경 변경용 아님
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
export PATH="$ROOT/.tools/bin:$PATH"
python3 - <<'PY'
import datetime,ipaddress,json,pathlib,urllib.request
from zoneinfo import ZoneInfo
root=pathlib.Path('.')
state=root/'.local/aws/terraform.tfstate'
assert not state.exists() or not json.loads(state.read_text()).get('resources'), 'Existing infrastructure: use aws audit or terraform plan with the preserved state'
identity=json.loads((root/'.local/aws/preflight/identity.json').read_text())
ami=json.loads((root/'.local/aws/preflight/ami.json').read_text())
with urllib.request.urlopen('https://checkip.amazonaws.com',timeout=20) as response:
    ip=response.read().decode().strip()
assert ipaddress.ip_address(ip).is_global
data={'aws_account_id':identity['Account'],'aws_profile':None,'admin_cidr':ip+'/32',
      'ssh_public_key':(root/'.local/aws/interview-aws.pub').read_text().strip(),
      'ami_id':ami['ImageId'],
      'expires_on':(datetime.datetime.now(ZoneInfo('Asia/Seoul')).date()+datetime.timedelta(days=14)).isoformat()}
(root/'.local/aws/deployment.auto.tfvars.json').write_text(json.dumps(data,indent=2)+'\n')
print('AWS account, administrator /32, pinned AMI and expiry tag configured.')
PY
terraform -chdir=environments/aws/terraform fmt
terraform -chdir=environments/aws/terraform validate
terraform -chdir=environments/aws/terraform plan -var-file=../../../.local/aws/deployment.auto.tfvars.json -input=false -out=../../../.local/aws/terraform.tfplan > .local/aws/terraform-plan.log
terraform -chdir=environments/aws/terraform show -json ../../../.local/aws/terraform.tfplan > .local/aws/terraform-plan.json
python3 - <<'PY'
import json,pathlib,collections
p=json.loads(pathlib.Path('.local/aws/terraform-plan.json').read_text())
changes=[r for r in p['resource_changes'] if r['change']['actions']!=['no-op']]
assert all(r['change']['actions'] in (['create'],['read']) for r in changes), 'Unexpected existing-resource change'
print('Plan action counts:',dict(collections.Counter(tuple(r['change']['actions']) for r in changes)))
instances=[r for r in changes if r['type']=='aws_instance']
assert len(instances)==4
for r in instances:
 a=r['change']['after'];print(r['address'],a['instance_type'],a['private_ip'])
volumes=[r for r in changes if r['type']=='aws_ebs_volume']
assert len(volumes)==1 and volumes[0]['change']['after']['size']==20
assert len([r for r in changes if r['type']=='aws_eip'])==2
print('PASS expected EC2=4, dedicated Ceph EBS=20GiB, EIP=2; only new resources.')
PY
