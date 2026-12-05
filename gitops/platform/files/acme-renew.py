# 역할: IP 인증서 발급·갱신
# 실행: ACME Job/CronJob의 worker1 컨테이너
# 입출력·영향: PUBLIC_IP·ACME state → 인증서와 지정 TLS Secret 변경; 80 포트 사용
"""Issue/renew an IP certificate and update only the assigned Kubernetes Secret."""
import base64
import hashlib
import json
import os
import pathlib
import ssl
import subprocess
import urllib.request

os.umask(0o077)
staging=os.environ.get('ACME_STAGING')=='true'
name='gateway-staging' if staging else 'gateway'
args=['certbot','certonly','--non-interactive','--agree-tos','--register-unsafely-without-email',
      '--preferred-profile','shortlived','--standalone','--ip-address',os.environ['PUBLIC_IP'],
      '--cert-name',name,'--config-dir','/state','--work-dir','/work','--logs-dir','/logs',
      '--keep-until-expiring']
if staging:
    args.append('--staging')
if os.environ.get('ACME_FORCE_RENEWAL') == 'true':
    args.remove('--keep-until-expiring')
    args.append('--force-renewal')
subprocess.run(args,check=True)
live=pathlib.Path('/state/live')/name
data={'tls.crt':base64.b64encode((live/'fullchain.pem').read_bytes()).decode(),
      'tls.key':base64.b64encode((live/'privkey.pem').read_bytes()).decode()}
sa=pathlib.Path('/var/run/secrets/kubernetes.io/serviceaccount')
url='https://'+os.environ['KUBERNETES_SERVICE_HOST']+':'+os.environ.get('KUBERNETES_SERVICE_PORT','443')
url+='/api/v1/namespaces/platform-gateway/secrets/'+os.environ['TARGET_SECRET']
request=urllib.request.Request(url,data=json.dumps({'data':data,'type':'kubernetes.io/tls'}).encode(),
    method='PATCH',headers={'Authorization':'Bearer '+(sa/'token').read_text().strip(),
                            'Content-Type':'application/merge-patch+json'})
with urllib.request.urlopen(request,context=ssl.create_default_context(cafile=str(sa/'ca.crt')),timeout=30) as response:
    response.read()
print('PASS certificate issued/renewed and assigned TLS Secret updated; chain SHA256 '+
      hashlib.sha256((live/'fullchain.pem').read_bytes()).hexdigest(),flush=True)
