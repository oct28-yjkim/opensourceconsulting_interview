#!/usr/bin/env bash
# 역할: 실제 AWS 자원과 Terraform 차이 점검
# 실행: AWS 인증된 WSL
# 입출력·영향: state·AWS API → 계획·보안그룹·볼륨·CPU credit 보고서; 차이가 있으면 실패
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
mkdir -p .local/aws/audit
# Output-only changes do not imply infrastructure drift. Inspect resource actions explicitly.
result=0
.tools/bin/terraform -chdir=environments/aws/terraform plan -var-file=../../../.local/aws/deployment.auto.tfvars.json -input=false -detailed-exitcode -out=../../../.local/aws/audit/final.tfplan > .local/aws/audit/terraform-plan.log 2>&1 || result=$?
if [[ "$result" != 0 && "$result" != 2 ]]; then tail -n 35 .local/aws/audit/terraform-plan.log; exit "$result"; fi
.tools/bin/terraform -chdir=environments/aws/terraform show -json ../../../.local/aws/audit/final.tfplan > .local/aws/audit/plan.json
python3 - <<'PY'
import json
data=json.load(open('.local/aws/audit/plan.json'))
assert all(r['change']['actions'] in (['no-op'],['read']) for r in data.get('resource_changes',[])), 'Infrastructure drift: inspect the saved plan'
print('PASS Terraform: no infrastructure changes')
PY
python3 - <<'PY'
import datetime as dt,json,pathlib,subprocess
root=pathlib.Path('.')
lab=json.loads((root/'.local/aws/terraform-output.json').read_text())['lab']['value']
ids=[n['instance_id'] for n in lab['nodes'].values()]
def aws(*args):
    return json.loads(subprocess.check_output(['aws',*args,'--output','json'],text=True))
instances=aws('ec2','describe-instances','--instance-ids',*ids)
nodes=[n for reservation in instances['Reservations'] for n in reservation['Instances']]
assert len(nodes)==4 and all(n['State']['Name']=='running' for n in nodes)
groups=sorted({group['GroupId'] for node in nodes for group in node['SecurityGroups']})
rules=aws('ec2','describe-security-groups','--group-ids',*groups)
(root/'.local/aws/audit/security-groups.json').write_text(json.dumps(rules,indent=2)+'\n')
volumes=aws('ec2','describe-volumes','--filters','Name=attachment.instance-id,Values='+','.join(ids))['Volumes']
assert len(volumes)==5 and sum(v['Size'] for v in volumes)==100 and all(v['Encrypted'] for v in volumes)
end=dt.datetime.now(dt.timezone.utc)
start=end-dt.timedelta(hours=1)
credits={}
for name,node in lab['nodes'].items():
    result=aws('cloudwatch','get-metric-statistics','--namespace','AWS/EC2','--metric-name','CPUCreditBalance',
        '--dimensions','Name=InstanceId,Value='+node['instance_id'],'--start-time',start.isoformat(),
        '--end-time',end.isoformat(),'--period','300','--statistics','Minimum')
    points=sorted(result['Datapoints'],key=lambda point:point['Timestamp'])
    credits[name]=points[-1]['Minimum'] if points else None
report={'timestampUTC':end.isoformat(),'runningInstances':4,'encryptedEBSVolumes':5,'totalEBSGiB':100,
        'terraformNoChanges':True,'latestCPUCreditBalance':credits}
(root/'.local/aws/audit/report.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
PY
