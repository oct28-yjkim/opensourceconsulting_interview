# 역할: 개인 PDF 전송 모듈
# 실행: resume/publish.py가 import
# 입출력·영향: content/selection.json·PDF → 임시 쓰기 Job·백업·해시 확인; PDF는 Git/ConfigMap에 넣지 않음
"""Publish a private PDF using a short-lived writer; never put PDF bytes in Git/ConfigMaps."""
import hashlib
import json
import secrets
import subprocess
import time

from common import ROOT, p


def publish_pdf(replace=False):
    state=p.STATE/'resume'
    selection=ROOT/'content/selection.json'
    selected=json.loads(selection.read_text()).get('pdf',False) if selection.exists() else False
    if not selected:
        if (state/'pdf-sha256').exists():
            raise RuntimeError('A private PDF is already published; restore .local/resume-content before publishing')
        return
    data=(ROOT/'content/resume.pdf').read_bytes()
    assert data.startswith(b'%PDF-') and 0 < len(data) <= 16*1024*1024, 'Expected a PDF up to 16 MiB'
    digest=hashlib.sha256(data).hexdigest()
    if replace:
        result=subprocess.run([p.KUBECTL,'-n','resume','exec','deployment/resume-web','--','sh','-c',
                               'if [ -f /usr/share/nginx/html/resume.pdf ]; then cat /usr/share/nginx/html/resume.pdf; fi'],
                              capture_output=True,check=True)
        if result.stdout:
            backup=state/('backup-'+hashlib.sha256(result.stdout).hexdigest()+'.pdf')
            backup.write_bytes(result.stdout)
            backup.chmod(0o600)
    name='resume-pdf-publish-'+secrets.token_hex(5)
    job={'apiVersion':'batch/v1','kind':'Job','metadata':{'name':name,'namespace':'resume'},
      'spec':{'backoffLimit':0,'activeDeadlineSeconds':240,'ttlSecondsAfterFinished':300,
        'template':{'spec':{'restartPolicy':'Never','automountServiceAccountToken':False,
          'nodeSelector':{'kubernetes.io/hostname':'worker2'},
          'securityContext':{'runAsNonRoot':True,'runAsUser':101,'runAsGroup':101,'fsGroup':101,
                             'seccompProfile':{'type':'RuntimeDefault'}},
          'containers':[{'name':'writer','image':'busybox:1.37.0',
            'command':['sh','-ec','while [ ! -f /tmp/done ]; do sleep 1; done'],
            'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,
                               'capabilities':{'drop':['ALL']}},
            'resources':{'requests':{'cpu':'10m','memory':'16Mi'},'limits':{'memory':'64Mi'}},
            'volumeMounts':[{'name':'content','mountPath':'/target'},{'name':'tmp','mountPath':'/tmp'}]}],
          'volumes':[{'name':'content','persistentVolumeClaim':{'claimName':'resume-content'}},
                     {'name':'tmp','emptyDir':{'sizeLimit':'1Mi'}}]}}}}
    p.apply(job)
    try:
        for attempt in range(30):
            pods=json.loads(p.kubectl('-n','resume','get','pod','-l','job-name='+name,'-o','json',capture=True))
            if pods['items']:
                break
            time.sleep(2)
        else:
            raise RuntimeError('PDF writer Pod was not created')
        pod=pods['items'][0]['metadata']['name']
        p.kubectl('-n','resume','wait','pod/'+pod,'--for=condition=Ready','--timeout=120s')
        temporary='/target/.'+name+'.pdf'
        script=f"set -eu; trap 'rm -f {temporary}' EXIT; cat >{temporary}; "
        script+=f"echo '{digest}  {temporary}' | sha256sum -c - >/dev/null; chmod 0444 {temporary}; "
        if replace:
            script+=f'mv {temporary} /target/resume.pdf; '
        else:
            script+=f'if [ -f /target/resume.pdf ]; then cmp {temporary} /target/resume.pdf; else mv {temporary} /target/resume.pdf; fi; '
        script+='touch /tmp/done'
        subprocess.run([p.KUBECTL,'-n','resume','exec','-i',pod,'--','sh','-ec',script],
                       input=data,capture_output=True,check=True)
        p.kubectl('-n','resume','wait','job/'+name,'--for=condition=Complete','--timeout=60s')
        p.private_write(state/'pdf-sha256',digest+'\n')
        print('Private PDF published to Ceph; source SHA256 verified.',flush=True)
    finally:
        p.kubectl('-n','resume','delete','job',name,'--ignore-not-found','--wait=false')
