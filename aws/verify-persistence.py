# 역할: 재시작과 DB 복원 시 데이터 유지 검사
# 실행: Bastion의 중단 가능한 점검 시간
# 입출력·영향: DB 백업·임시 DB 복원·앱 Pod 재생성 → PVC·계정·파일·지표 비교; 서비스 중단 가능
"""Validate a private DB restore and recreate application Pods without replacing PVCs."""
import hashlib
import json
import os
import pathlib
import secrets
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'resume'))
from common import p
os.umask(0o077)
folder=p.STATE/'aws-backups'/time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())
folder.mkdir(mode=0o700,parents=True)
query="""SELECT (SELECT count(*) FROM realm),(SELECT count(*) FROM user_entity),
(SELECT count(*) FROM client),(SELECT md5(string_agg(id||':'||username,',' ORDER BY id)) FROM user_entity);"""

def identity(database='keycloak'):
    return p.kubectl('-n','keycloak','exec','postgres-0','--','psql','-U','postgres',
                     '-d',database,'-At','-c',query,capture=True).strip()

before=identity()
dump=folder/'keycloak.dump'
with dump.open('wb') as output:
    result=subprocess.run([p.KUBECTL,'-n','keycloak','exec','postgres-0','--',
        'pg_dump','-U','keycloak','-d','keycloak','-Fc'],stdout=output,stderr=subprocess.PIPE)
assert result.returncode==0, 'AWS database backup failed'
scratch='aws_restore_verify_'+secrets.token_hex(5)
p.kubectl('-n','keycloak','exec','postgres-0','--','createdb','-U','postgres','-O','keycloak',scratch)
try:
    with dump.open('rb') as source:
        result=subprocess.run([p.KUBECTL,'-n','keycloak','exec','-i','postgres-0','--',
            'pg_restore','-U','keycloak','-d',scratch,'--no-owner','--exit-on-error'],
            stdin=source,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    (folder/'restore.log').write_bytes(result.stderr)
    assert result.returncode==0, 'Inspect private restore.log'
    assert identity(scratch)==before, 'Restored identities differ from the new AWS database'
finally:
    p.kubectl('-n','keycloak','exec','postgres-0','--','dropdb','-U','postgres','--if-exists',scratch)
print('PASS fresh AWS DB logical backup restored into a separate temporary DB; identity fingerprints match',flush=True)

claims={}
for namespace,claim in [('keycloak','postgres-data-ceph'),('resume','resume-content'),('rook-ceph','prometheus-data')]:
    obj=json.loads(p.kubectl('-n',namespace,'get','pvc',claim,'-o','json',capture=True))
    claims[namespace+'/'+claim]={'uid':obj['metadata']['uid'],'pv':obj['spec']['volumeName']}

p.ensure_port_forward('rook-ceph','svc/interview-prometheus',19090,9090)
sample_time=int(time.time())-20
def samples():
    url='http://127.0.0.1:19090/api/v1/query?'+urllib.parse.urlencode({'query':'up','time':sample_time})
    with urllib.request.urlopen(url,timeout=20) as response:
        result=json.load(response)['data']['result']
    return {item['metric']['job']:item['value'][1] for item in result}
saved_samples=samples()
assert saved_samples=={'ceph-mgr':'1','ceph-exporter':'1','prometheus':'1'}

old_uid=json.loads(p.kubectl('-n','keycloak','get','pod','postgres-0','-o','json',capture=True))['metadata']['uid']
p.kubectl('-n','keycloak','delete','pod','postgres-0','--wait=true')
p.kubectl('-n','keycloak','rollout','status','statefulset/postgres','--timeout=300s')
new_uid=json.loads(p.kubectl('-n','keycloak','get','pod','postgres-0','-o','json',capture=True))['metadata']['uid']
assert old_uid!=new_uid and identity()==before
print('PASS PostgreSQL Pod recreated; fresh AWS users/realms/clients persisted on Ceph',flush=True)

for namespace,deployment in [('resume','resume-web'),('rook-ceph','interview-prometheus')]:
    p.kubectl('-n',namespace,'rollout','restart','deployment/'+deployment)
    p.kubectl('-n',namespace,'rollout','status','deployment/'+deployment,'--timeout=300s')
# Refresh the port-forward because its previous Pod was terminated.
forward=p._FORWARDS.pop(19090)
forward.terminate()
forward.wait(timeout=10)
p.ensure_port_forward('rook-ceph','svc/interview-prometheus',19090,9090)
assert samples()==saved_samples, 'Historical Prometheus samples were lost'
print('PASS Prometheus samples from before its restart remain queryable',flush=True)
for name,expected in claims.items():
    namespace,claim=name.split('/')
    obj=json.loads(p.kubectl('-n',namespace,'get','pvc',claim,'-o','json',capture=True))
    assert obj['metadata']['uid']==expected['uid'] and obj['spec']['volumeName']==expected['pv']
p.command([sys.executable,str(p.PAYLOAD/'platform/verify.py')])
p.command([sys.executable,str(p.PAYLOAD/'resume/verify.py')])
p.command([sys.executable,str(p.PAYLOAD/'resume/monitoring.py'),'--verify-only'])
report={'timestampUTC':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
        'backupSHA256':hashlib.sha256(dump.read_bytes()).hexdigest(),'backupBytes':dump.stat().st_size,
        'restoredIdentityMatch':True,'postgresRecreated':True,'claimsUnchanged':claims,
        'prometheusHistoricalSamplesRetained':True,'functionalChecksPassed':True}
(folder/'report.json').write_text(json.dumps(report,indent=2)+'\n')
print('PASS all three Ceph PVC identities retained and functional checks passed',flush=True)
print('Private AWS backup and report: '+str(folder),flush=True)
