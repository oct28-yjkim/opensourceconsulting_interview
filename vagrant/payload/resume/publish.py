# 역할: 개인 HTML·PDF 명시적 교체
# 실행: aws-lab resume-publish → Bastion
# 입출력·영향: resume/content → 기존 파일 백업·쓰기 Job·PVC 교체·기능 검사
"""Explicit private-content publication; normal GitOps sync preserves existing files."""
import argparse
import hashlib
import secrets
from common import ROOT,p,wait_json
STATE=p.STATE/'resume'

def seed_content(replace=False):
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    wait_json(['-n','resume','get','pvc','resume-content'],lambda v:v.get('status',{}).get('phase')=='Bound','Ceph PVC')
    from pdf_content import publish_pdf
    publish_pdf(replace=replace)
    content=(ROOT/'content/index.html').read_text()
    digest=hashlib.sha256(content.encode()).hexdigest()
    name='resume-content-seed-'+digest[:10]+'-'+secrets.token_hex(3)
    if replace:
        old=p.kubectl('-n','resume','exec','deployment/resume-web','--','cat',
                      '/usr/share/nginx/html/index.html',capture=True)
        old_digest=hashlib.sha256(old.encode()).hexdigest()
        p.private_write(STATE/('backup-'+old_digest+'.html'),old)
    p.apply({'apiVersion':'v1','kind':'ConfigMap','metadata':{'name':'resume-content-seed','namespace':'resume'},
             'data':{'index.html':content}})
    job={'apiVersion':'batch/v1','kind':'Job','metadata':{'name':name,'namespace':'resume'},
         'spec':{'backoffLimit':0,'activeDeadlineSeconds':240,'ttlSecondsAfterFinished':3600,'template':{'spec':{
            'restartPolicy':'Never','automountServiceAccountToken':False,
            'nodeSelector':{'kubernetes.io/hostname':'worker2'},
            'securityContext':{'runAsNonRoot':True,'runAsUser':101,'runAsGroup':101,'fsGroup':101,
                               'seccompProfile':{'type':'RuntimeDefault'}},
            'containers':[{'name':'copy','image':'busybox:1.37.0','command':['sh','-ec',
              ('if [ -f /target/index.html ]; then cmp /source/index.html /target/index.html; '
              'else cp /source/index.html /target/.index.tmp; chmod 0444 /target/.index.tmp; '
              'mv /target/.index.tmp /target/index.html; fi; sha256sum /target/index.html') if not replace else
              'cp /source/index.html /target/.index.tmp; chmod 0444 /target/.index.tmp; '
              'mv /target/.index.tmp /target/index.html; sha256sum /target/index.html'],
              'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,'capabilities':{'drop':['ALL']}},
              'resources':{'requests':{'cpu':'10m','memory':'16Mi'},'limits':{'memory':'64Mi'}},
              'volumeMounts':[{'name':'content','mountPath':'/target'},
                              {'name':'source','mountPath':'/source','readOnly':True}]}],
            'volumes':[{'name':'content','persistentVolumeClaim':{'claimName':'resume-content'}},
                       {'name':'source','configMap':{'name':'resume-content-seed'}}]}}}}
    p.apply(job)
    p.kubectl('-n','resume','wait','job/'+name,'--for=condition=Complete','--timeout=300s')
    p.private_write(STATE/'content-sha256',digest+'\n')
    print('HTML stored on Ceph. Web containers mount this volume read-only.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replace',action='store_true',required=True)
    parser.parse_args()
    seed_content(replace=True)
    from verify import main
    main()
