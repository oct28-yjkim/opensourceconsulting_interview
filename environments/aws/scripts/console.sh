#!/usr/bin/env bash
# 역할: worker2 EC2 상태·콘솔 로그 조회
# 실행: AWS 인증된 WSL
# 입출력·영향: Terraform 출력·AWS API → .local/aws/worker2-console.log; 재부팅 없음
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python3 - <<'PY'
import base64,json,pathlib,re,subprocess
root=pathlib.Path('.')
node=json.loads((root/'.local/aws/terraform-output.json').read_text())['lab']['value']['nodes']['worker2']
status=subprocess.check_output(['aws','ec2','describe-instance-status','--instance-ids',node['instance_id'],'--include-all-instances','--output','json'],text=True)
entry=json.loads(status)['InstanceStatuses'][0]
print(json.dumps({'state':entry['InstanceState']['Name'],'instanceCheck':entry['InstanceStatus']['Status'],
                  'systemCheck':entry['SystemStatus']['Status']}))
result=json.loads(subprocess.check_output(['aws','ec2','get-console-output','--instance-id',node['instance_id'],'--latest','--output','json'],text=True))
output=result.get('Output','')
try: output=base64.b64decode(output,validate=True).decode(errors='replace')
except ValueError: pass
(root/'.local/aws/worker2-console.log').write_text(output)
output=re.sub(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])','',output)
print('Console timestamp: '+str(result.get('Timestamp')))
print('\n'.join(line for line in output.splitlines() if line.strip())[-1800:])
PY
