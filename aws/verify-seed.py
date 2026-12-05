# 역할: 빈 볼륨 초기화와 재실행 보존 검사
# 실행: Bastion의 선택 검사
# 입출력·영향: Git seed 코드·임시 emptyDir Job → 샘플과 기존 파일 보존 확인 → Job 정리
"""Exercise the Git-managed seed script on an empty temporary volume and rerun it."""
import copy
import json
import pathlib
import secrets
import shlex
import sys
import yaml
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'resume'))
from common import ROOT,p

job=yaml.safe_load((ROOT/'gitops/seed.yaml').read_text())
name='resume-seed-check-'+secrets.token_hex(4)
job['metadata']={'name':name,'namespace':'resume'}
job['spec']['ttlSecondsAfterFinished']=300
pod=job['spec']['template']['spec']
volume=next(v for v in pod['volumes'] if v['name']=='content')
volume.pop('persistentVolumeClaim')
volume['emptyDir']={'sizeLimit':'1Mi'}
container=pod['containers'][0]
script=container['command'][2]
container['command'][2]=(script+'\ncmp /sample/index.html /content/index.html\n'
    +"chmod 0644 /content/index.html\nprintf 'keep-existing-content' > /content/index.html\n"
    +'sh -ec '+shlex.quote(script)+'\n'
    +"test \"$(cat /content/index.html)\" = keep-existing-content\n"
    +"echo 'PASS empty volume initialization and rerun preserve existing content'\n")
try:
    p.kubectl('create','-f','-',data=json.dumps(job))
    p.kubectl('-n','resume','wait','job/'+name,'--for=condition=Complete','--timeout=330s')
    p.kubectl('-n','resume','logs','job/'+name)
finally:
    p.kubectl('-n','resume','delete','job',name,'--ignore-not-found','--wait=true')
