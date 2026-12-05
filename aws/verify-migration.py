# 역할: GitOps 전환 전후 데이터 동일성 비교
# 실행: Bastion, before 또는 after 인수
# 입출력·영향: PVC·파일·DB·Secret → 비공개 기준값·DB 백업 또는 비교; 신규 설치에는 불필요
"""Keep private before/after evidence for GitOps adoption without replacing data."""
import argparse
import base64
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'resume'))
from common import p

os.umask(0o077)
folder=p.STATE/'aws-gitops-migration'
folder.mkdir(mode=0o700,parents=True,exist_ok=True)

def get(kind,name,namespace):
    return json.loads(p.kubectl('-n',namespace,'get',kind,name,'-o','json',capture=True))

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()

def snapshot():
    claims={}
    for namespace,name in [('keycloak','postgres-data-ceph'),('resume','resume-content'),('rook-ceph','prometheus-data')]:
        claim=get('pvc',name,namespace)
        claims[namespace+'/'+name]={'uid':claim['metadata']['uid'],'pv':claim['spec']['volumeName']}
    cluster=get('cephcluster','rook-ceph','rook-ceph')
    query="""SELECT (SELECT count(*) FROM realm),(SELECT count(*) FROM user_entity),
    (SELECT count(*) FROM client),(SELECT md5(string_agg(id||':'||username,',' ORDER BY id)) FROM user_entity),
    (SELECT md5(string_agg(id||':'||secret_data,',' ORDER BY id)) FROM credential);"""
    database=p.kubectl('-n','keycloak','exec','postgres-0','--','psql','-U','postgres','-d','keycloak','-At','-c',query,capture=True).strip()
    files=p.kubectl('-n','resume','exec','deployment/resume-web','--','sha256sum',
                    '/usr/share/nginx/html/index.html','/usr/share/nginx/html/resume.pdf',capture=True).strip()
    secrets={}
    for namespace,name in [('keycloak','platform-credentials'),('resume','resume-auth'),('argocd','argocd-secret'),
                           ('rook-ceph','rook-ceph-dashboard-password'),('rook-ceph','rook-csi-rbd-provisioner'),
                           ('rook-ceph','rook-csi-rbd-node')]:
        secrets[namespace+'/'+name]=digest(get('secret',name,namespace).get('data',{}))
    state={str(path.relative_to(p.STATE)):hashlib.sha256(path.read_bytes()).hexdigest()
           for path in [p.STATE/'secrets.json',p.STATE/'resume/secrets.json']}
    return {'claims':claims,'cephFSID':cluster['status']['ceph']['fsid'],'identities':database,
            'content':files,'secretHashes':secrets,'credentialFiles':state}

parser=argparse.ArgumentParser()
parser.add_argument('action',choices=['before','after'])
args=parser.parse_args()
current=snapshot()
if args.action=='before':
    assert not (folder/'before.json').exists(), 'Baseline already exists; do not overwrite migration evidence'
    (folder/'before.json').write_text(json.dumps(current,indent=2)+'\n')
    with (folder/'keycloak.dump').open('wb') as output:
        result=subprocess.run([p.KUBECTL,'-n','keycloak','exec','postgres-0','--','pg_dump','-U','keycloak','-d','keycloak','-Fc'],
                              stdout=output,stderr=subprocess.PIPE)
    assert result.returncode==0, 'Private database backup failed'
    for namespace,name in [('argocd','resume')]:
        (folder/(name+'-application.json')).write_text(json.dumps(get('application',name,namespace),indent=2)+'\n')
    print('PASS private migration baseline and current AWS DB backup saved; no data restarted or changed')
else:
    before=json.loads((folder/'before.json').read_text())
    for key in before:
        assert current[key]==before[key], f'Migration changed {key}; inspect private evidence'
    (folder/('after-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'.json')).write_text(json.dumps(current,indent=2)+'\n')
    print('PASS PVC/PV identities, Ceph FSID, HTML/PDF, database identities/passwords and existing Secrets unchanged')
