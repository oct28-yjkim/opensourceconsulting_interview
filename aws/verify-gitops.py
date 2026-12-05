"""Exercise Argo CD revision rollback and restore the configured AWS branch."""
import argparse
import json
import pathlib
import re
import sys
import time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'resume'))
from common import p, wait_json
parser=argparse.ArgumentParser()
parser.add_argument('--previous',required=True)
parser.add_argument('--current',required=True)
args=parser.parse_args()
assert re.fullmatch(r'[a-f0-9]{40}',args.previous)
assert re.fullmatch(r'[a-f0-9]{40}',args.current)
assert p.LAB.get('environment')=='aws'
p.kubectl('-n','argocd','annotate','application','resume','argocd.argoproj.io/refresh=hard','--overwrite')
app=wait_json(['-n','argocd','get','application','resume'],lambda obj:
    obj.get('status',{}).get('sync',{}).get('revision')==args.current and
    obj['status']['sync'].get('status')=='Synced' and obj['status'].get('health',{}).get('status')=='Healthy',
    'new AWS Git commit',600)
branch=p.CONFIG['git_revision']
assert app['spec']['source']['targetRevision']==branch=='codex/aws-kubespray'
current=app['status']['sync']['revision']
assert current!=args.previous

def revision(target, expected):
    p.kubectl('-n','argocd','patch','application','resume','--type=merge','--patch-file=/dev/stdin',
        data=json.dumps({'spec':{'source':{'targetRevision':target}},'metadata':{'annotations':{'argocd.argoproj.io/refresh':'hard'}}}))
    wait_json(['-n','argocd','get','application','resume'],lambda obj:
        obj.get('status',{}).get('sync',{}).get('revision')==expected and
        obj['status']['sync'].get('status')=='Synced' and obj['status'].get('health',{}).get('status')=='Healthy',
        'GitOps revision '+expected[:12],600)
    for name in ('resume-web','resume-auth'):
        p.kubectl('-n','resume','rollout','status','deployment/'+name,'--timeout=180s')

def markers():
    values=[]
    for name in ('resume-web','resume-auth'):
        obj=json.loads(p.kubectl('-n','resume','get','deployment',name,'-o','json',capture=True))
        values.append(obj['spec']['template']['metadata'].get('annotations',{}).get('lab.interview/aws-release'))
    return values

assert markers()==['aws-20261205','aws-20261205']
try:
    revision(args.previous,args.previous)
    assert markers()==[None,None]
    print('PASS prior Git commit restored both workload templates through Argo CD',flush=True)
finally:
    revision(branch,current)
assert markers()==['aws-20261205','aws-20261205']
print('PASS AWS branch restored; both workloads Synced/Healthy',flush=True)
(p.STATE/'aws-gitops-verification.json').write_text(json.dumps({'previous':args.previous,
    'restored':current,'branch':branch,'rollbackPassed':True,'rollForwardPassed':True},indent=2)+'\n')
