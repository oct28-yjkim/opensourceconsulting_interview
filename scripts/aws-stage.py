# 역할: AWS 실행 소스 조립
# 실행: runtime·sync-runtime·code-check가 WSL에서 호출
# 입출력·영향: Terraform 기반 lab·GitOps 값 → .local/payload; 주소 일치 검사·기존 개인 content 보존
"""Build AWS runtime from this checkout; never overwrite GitOps or private content."""
import json
import os
import pathlib
import shutil
import subprocess
import yaml

os.umask(0o077)
ROOT=pathlib.Path(__file__).resolve().parent.parent
runtime=ROOT/'.local/payload'
shutil.copytree(ROOT/'vagrant/payload',runtime,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
shutil.copytree(ROOT/'aws',runtime/'aws',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','tests'))
lab=json.loads((ROOT/'.local/aws-lab.json').read_text())
(runtime/'lab.json').write_text(json.dumps(lab,indent=2)+'\n')
config=yaml.safe_load((runtime/'platform/config.yaml').read_text())
values=yaml.safe_load((ROOT/'gitops/aws/platform-values.yaml').read_text())
assert values['baseURL']=='https://'+lab['public_ip']
assert values['edgeIP']==lab['nodes']['worker1']['ip']
config.update({'public_url':values['baseURL'],'gateway_port':443,'tls_mode':'public',
    'keycloak_admin_url':'http://127.0.0.1:18081','ceph_dashboard_url':'http://127.0.0.1:17000/ceph-dashboard',
    'git_revision':'codex/aws-kubespray','gitops_path':'gitops/aws/resume','certbot_image':values['acme']['image']})
(runtime/'platform/config.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
shutil.copytree(ROOT/'gitops/aws/resume',runtime/'resume/gitops',dirs_exist_ok=True)
rendered=subprocess.check_output([str(ROOT/'.tools/bin/helm'),'template','interview-platform',str(ROOT/'gitops/platform'),
    '-n','rook-ceph','-f',str(ROOT/'gitops/aws/platform-values.yaml'),'--set','cephDisk=/dev/checked-at-bootstrap',
    '--show-only','templates/acme.yaml'],text=True)
(runtime/'aws/acme-bootstrap.yaml').write_text(rendered)
subprocess.run([__import__('sys').executable,str(runtime/'aws/cleanup-runtime.py')],check=True)
print('AWS runtime rendered from the AWS checkout; GitOps and private content left intact.')
