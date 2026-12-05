"""Check the real HTTPS/OIDC flow, authorization, GitOps and read-only storage."""
import hashlib
import http.cookiejar
import json
import ssl
import subprocess
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from common import p


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.action=None
        self.fields={}
        self.active=False

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='form' and attrs.get('id')=='kc-form-login':
            self.action=attrs.get('action'); self.active=True
        if self.active and tag=='input' and attrs.get('name') and attrs.get('type')=='hidden':
            self.fields[attrs['name']]=attrs.get('value','')

    def handle_endtag(self,tag):
        if tag=='form': self.active=False


def browser():
    context=ssl.create_default_context(cafile=str(p.STATE/'ca.crt'))
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),
                                      urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def sign_in(client,path,username,password):
    with client.open(p.BASE+path,timeout=30) as response:
        page=response.read().decode(); page_url=response.url
    form=LoginForm(); form.feed(page)
    assert form.action, 'Expected Keycloak login form'
    action=urllib.parse.urljoin(page_url,form.action)
    assert urllib.parse.urlsplit(action).netloc==urllib.parse.urlsplit(p.BASE).netloc
    form.fields.update({'username':username,'password':password})
    with client.open(urllib.request.Request(action,data=urllib.parse.urlencode(form.fields).encode()),timeout=30) as response:
        return response.url,response.read()


def denied(request,allowed=(401,403,404,405)):
    try:
        response=request()
        response.close()
    except urllib.error.HTTPError as error:
        assert error.code in allowed, f'Unexpected denial status: {error.code}'
    else:
        raise AssertionError('An unauthorized request succeeded')


def check_network_boundary():
    """An unrelated Pod must not reach either private application Service."""
    name='resume-access-check-'+uuid.uuid4().hex[:8]
    script='''set -eu
nslookup resume-web.resume.svc.cluster.local >/dev/null
for target in resume-web:8080 resume-auth:4180; do
  if wget -T 4 -O /dev/null "http://$target/" >/tmp/result 2>&1; then
    echo "Unexpected direct access: $target"; exit 1
  fi
  grep -qi 'timed out' /tmp/result
  echo "Blocked direct access: $target"
done'''
    p.apply({'apiVersion':'batch/v1','kind':'Job','metadata':{'name':name,'namespace':'resume'},
      'spec':{'backoffLimit':0,'activeDeadlineSeconds':90,'ttlSecondsAfterFinished':300,
        'template':{'spec':{'restartPolicy':'Never','automountServiceAccountToken':False,
          'securityContext':{'runAsNonRoot':True,'runAsUser':65532,'runAsGroup':65532,
                             'seccompProfile':{'type':'RuntimeDefault'}},
          'containers':[{'name':'probe','image':'busybox:1.37.0','command':['sh','-ec',script],
            'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,
                               'capabilities':{'drop':['ALL']}},
            'resources':{'requests':{'cpu':'5m','memory':'8Mi'},'limits':{'memory':'32Mi'}},
            'volumeMounts':[{'name':'tmp','mountPath':'/tmp'}]}],
          'volumes':[{'name':'tmp','emptyDir':{'sizeLimit':'1Mi'}}]}}}})
    try:
        p.kubectl('-n','resume','wait','job/'+name,'--for=condition=Complete','--timeout=100s')
        p.kubectl('-n','resume','logs','job/'+name)
    finally:
        p.kubectl('-n','resume','delete','job',name,'--ignore-not-found','--wait=false')
    print('PASS unrelated Pods cannot bypass authentication through private Services',flush=True)


def main():
    access=json.loads((p.STATE/'web-access.json').read_text())
    client=browser()
    pdf_hash=p.STATE/'resume/pdf-sha256'
    for path in ['/', '/index.html']+(['/resume.pdf'] if pdf_hash.exists() else []):
        with client.open(p.BASE+path,timeout=30) as response:
            raw=response.read().decode()
            assert 'kc-form-login' in raw and 'Sample resume · Interview lab' not in raw
    print('PASS anonymous requests require Keycloak login',flush=True)
    url,raw=sign_in(browser(), '/', 'viewer', access['resume_viewer']['password'])
    assert url.startswith(p.BASE+'/') and '<html' in raw.decode().lower()
    expected=(p.STATE/'resume/content-sha256').read_text().strip()
    assert hashlib.sha256(raw).hexdigest()==expected, 'Served content differs from Ceph seed'
    client=browser()
    sign_in(client,'/','viewer',access['resume_viewer']['password'])
    if pdf_hash.exists():
        with client.open(p.BASE+'/resume.pdf',timeout=30) as response:
            pdf=response.read()
            assert response.headers.get_content_type()=='application/pdf'
            assert response.headers.get('X-Frame-Options')=='SAMEORIGIN'
            assert 'no-store' in response.headers.get('Cache-Control','')
        assert pdf.startswith(b'%PDF-') and hashlib.sha256(pdf).hexdigest()==pdf_hash.read_text().strip()
        with client.open(urllib.request.Request(p.BASE+'/resume.pdf',headers={'Range':'bytes=0-31'}),timeout=20) as response:
            assert response.status==206 and response.read()==pdf[:32], 'PDF range requests failed'
        for method in ['PUT','DELETE']:
            denied(lambda:client.open(urllib.request.Request(p.BASE+'/resume.pdf',data=b'change',method=method),timeout=20))
        print('PASS PDF authentication, original bytes, same-origin framing and write/delete rejection',flush=True)
    for method in ['POST','PUT','DELETE']:
        denied(lambda:client.open(urllib.request.Request(p.BASE+'/index.html',data=b'change',method=method),timeout=20))
    print('PASS viewer login, exact Ceph file, and HTTP write/delete rejection',flush=True)
    with client.open(p.BASE+'/oauth2/sign_out',timeout=30) as response:
        assert 'kc-form-login' in response.read().decode(), 'Keycloak SSO remained active after logout'
    print('PASS logout ends the website and Keycloak SSO session',flush=True)
    pods=json.loads(p.kubectl('-n','resume','get','pods','-l','app=resume-web','-o','json',capture=True))['items']
    pod=next(x for x in pods if x['status']['phase']=='Running')
    assert pod['spec']['serviceAccountName']=='service-resume'
    assert pod['spec']['automountServiceAccountToken'] is False
    mounts=pod['spec']['containers'][0]['volumeMounts']
    assert next(m for m in mounts if m['name']=='content')['readOnly'] is True
    result=subprocess.run([p.KUBECTL,'-n','resume','exec',pod['metadata']['name'],'--','sh','-c',
                           'test ! -e /var/run/secrets/kubernetes.io/serviceaccount/token && '
                           'if touch /usr/share/nginx/html/.write-probe 2>/tmp/write-error; then exit 1; fi; '
                           'grep -qi "read-only file system" /tmp/write-error'],capture_output=True,text=True)
    assert result.returncode==0, 'Read-only filesystem or token check failed'
    for verb,resource in [('update','deployments'),('delete','pods'),('get','secrets')]:
        result=subprocess.run([p.KUBECTL,'auth','can-i',verb,resource,'-n','resume',
                               '--as=system:serviceaccount:resume:service-resume'],capture_output=True,text=True)
        assert result.stdout.strip()=='no', 'ServiceAccount has unexpected permissions'
    print('PASS service-resume identity, no API token, no mutation/secret permissions, read-only mount',flush=True)
    check_network_boundary()
    argo=browser()
    sign_in(argo,'/argocd/auth/login?'+urllib.parse.urlencode({'return_url':p.BASE+'/argocd/'}),
            'viewer',access['resume_viewer']['password'])
    denied(lambda:argo.open(p.BASE+'/argocd/api/v1/applications/resume',timeout=20),(403,404))
    print('PASS resume viewer cannot access Argo CD application administration',flush=True)
    app=json.loads(p.kubectl('-n','argocd','get','application','resume','-o','json',capture=True))
    assert app['status']['sync']['status']=='Synced' and app['status']['health']['status']=='Healthy'
    assert len(app['status']['sync']['revision'])==40
    print('PASS Argo CD Synced/Healthy at Git revision '+app['status']['sync']['revision'],flush=True)
    cluster=json.loads(p.kubectl('-n','rook-ceph','get','cephcluster','rook-ceph','-o','json',capture=True))
    assert cluster['status']['phase']=='Ready'
    pvc=json.loads(p.kubectl('-n','resume','get','pvc','resume-content','-o','json',capture=True))
    assert pvc['status']['phase']=='Bound' and pvc['spec']['storageClassName']=='rook-resume-rbd'
    with browser().open(p.BASE+'/ceph-dashboard/',timeout=30) as response:
        assert response.status==200
    request=urllib.request.Request(p.BASE+'/ceph-dashboard/api/auth',
        data=json.dumps(access['ceph_admin']).encode(),
        headers={'Content-Type':'application/json','Accept':'application/vnd.ceph.api.v1.0+json'})
    with browser().open(request,timeout=30) as response:
        result=json.load(response)
        assert result.get('token') and result.get('username')=='admin'
    print('PASS Ceph RBD PVC and dashboard administrator login',flush=True)
    request=urllib.request.Request(p.BASE+'/ceph-dashboard/api/settings/prometheus_api_host',
        headers={'Authorization':'Bearer '+result['token'],'Accept':'application/vnd.ceph.api.v1.0+json'})
    with browser().open(request,timeout=20) as response:
        monitoring=json.load(response)
    if not monitoring['value']:
        print('INFO Prometheus is not configured; dashboard metric charts are unavailable.',flush=True)
    else:
        from monitoring import verify as verify_monitoring
        verify_monitoring()


if __name__=='__main__':
    main()
