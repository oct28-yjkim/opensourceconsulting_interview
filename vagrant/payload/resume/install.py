"""Install the local storage and identity prerequisites, then let Argo CD deploy."""
import base64
import argparse
import hashlib
import json
import os
import pathlib
import secrets
import subprocess
import time
import urllib.error
import urllib.request

import yaml
from common import ROOT, PAYLOAD, p, affinity

ROOK_VERSION = 'v1.21.3'
ROOK_SHA = '5d586451f848870bfab5dcd8804ed59c0ceb61c5b2cffd14268127dd4b33eaab'
BRANCH = 'codex/vagrant-lab'
STATE = p.STATE / 'resume'


def ssh(node):
    return ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=15', '-i', str(pathlib.Path.home()/'.ssh/interview-lab'),
            'vagrant@' + p.LAB['nodes'][node]['ip']]


def wait_json(args, predicate, description, seconds=900):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = json.loads(p.kubectl(*args, '-o', 'json', capture=True))
        if predicate(value):
            print('Ready: ' + description, flush=True)
            return value
        time.sleep(5)
    raise RuntimeError('Timed out waiting for ' + description)


def credentials():
    os.umask(0o077)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = STATE/'secrets.json'
    if target.exists():
        return json.loads(target.read_text())
    assert not p.kubectl('-n', 'resume', 'get', 'secret', 'resume-auth',
                         '--ignore-not-found', '-o', 'name', capture=True).strip(), \
        'Restore resume secrets before reinstalling'
    data = {'client_secret': secrets.token_urlsafe(32), 'viewer_password': secrets.token_urlsafe(24),
            'cookie_secret': base64.urlsafe_b64encode(os.urandom(32)).decode()}
    p.private_write(target, json.dumps(data, indent=2)+'\n')
    return data


def storage():
    disk = p.command(ssh('worker1') + [f'sudo python3 - {p.LAB["nodes"]["worker1"]["data_disk_gb"]}'],
                     (ROOT/'check-ceph-disk.py').read_text(), capture=True).strip()
    assert disk.startswith('/dev/disk/by-id/ata-VBOX_HARDDISK_VB')
    for node in ['worker1', 'worker2']:
        p.command(ssh(node) + ['sudo modprobe rbd'])
    helm = pathlib.Path.home()/'.local/bin/helm'
    if not helm.exists():
        binary = subprocess.check_output(ssh('cp1') + ['cat /usr/local/bin/helm'])
        helm.write_bytes(binary)
        helm.chmod(0o755)
    chart = STATE/f'rook-ceph-{ROOK_VERSION}.tgz'
    if not chart.exists():
        with urllib.request.urlopen(f'https://charts.rook.io/release/rook-ceph-{ROOK_VERSION}.tgz', timeout=90) as response:
            chart.write_bytes(response.read())
    assert hashlib.sha256(chart.read_bytes()).hexdigest() == ROOK_SHA, 'Rook chart checksum mismatch'
    rendered = p.command([str(helm), 'template', 'rook-ceph', str(chart), '-n', 'rook-ceph',
                          '--include-crds', '--kube-version', '1.36.4', '-f', str(ROOT/'ceph-values.yaml')], capture=True)
    objects = [o for o in yaml.safe_load_all(rendered) if o and
               not o.get('metadata', {}).get('annotations', {}).get('helm.sh/hook')]
    # The separate driver chart supplies both Driver CRs and their scoped RBAC.
    csi_chart=STATE/'ceph-csi-drivers-1.1.0.tgz'
    if not csi_chart.exists():
        with urllib.request.urlopen('https://github.com/ceph/ceph-csi-operator/releases/download/v1.1.0/ceph-csi-drivers-1.1.0.tgz',timeout=90) as response:
            csi_chart.write_bytes(response.read())
    assert hashlib.sha256(csi_chart.read_bytes()).hexdigest()=='5fd7eabfd47a45139bad212c7aeb561e1f934973a2332540154b65035c4b7bd6'
    csi_rendered=p.command([str(helm),'template','ceph-csi-drivers',str(csi_chart),'-n','rook-ceph',
                           '-f',str(ROOT/'csi-values.yaml')],capture=True)
    objects.extend(o for o in yaml.safe_load_all(csi_rendered) if o)
    crds = [o for o in objects if o['kind'] == 'CustomResourceDefinition']
    p.apply(crds)
    for obj in crds:
        p.kubectl('wait', 'crd/'+obj['metadata']['name'], '--for=condition=Established', '--timeout=120s')
    output = []
    for obj in objects:
        if obj['kind'] == 'CustomResourceDefinition':
            continue
        if obj['kind'] == 'Driver':
            if 'cephfs' in obj['metadata']['name'] or 'nfs' in obj['metadata']['name']:
                continue
            ds = obj.setdefault('spec', {})
            ds.setdefault('controllerPlugin', {}).update({'replicas': 1, 'affinity': affinity(['worker2'])})
            ds.setdefault('nodePlugin', {}).update({'affinity': affinity(['worker1','worker2'])})
            for key, containers in [('nodePlugin', ['plugin','registrar','liveness']),
                                    ('controllerPlugin', ['plugin','provisioner','attacher','resizer','snapshotter','liveness'])]:
                ds[key]['resources'] = {c: {'requests': {'cpu': '10m', 'memory': '32Mi'},
                    'limits': {'memory': '384Mi' if c == 'plugin' else '128Mi'}} for c in containers}
        output.append(obj)
    p.apply(output)
    p.kubectl('-n', 'rook-ceph', 'rollout', 'status', 'deployment/rook-ceph-operator', '--timeout=600s')
    text = (ROOT/'ceph.yaml').read_text().replace('__CEPH_DISK__', disk)
    p.apply(list(yaml.safe_load_all(text)))
    wait_json(['-n','rook-ceph','get','cephcluster','rook-ceph'],
              lambda v: v.get('status',{}).get('phase')=='Ready', 'Ceph cluster', 1200)
    wait_json(['-n','rook-ceph','get','cephblockpool','resume-pool'],
              lambda v: v.get('status',{}).get('phase')=='Ready', 'resume RBD pool')


def identity(data):
    admin = json.loads((p.STATE/'secrets.json').read_text())
    token = p.login('lab-admin', admin['keycloak_admin_password'])
    prefix = f'/auth/admin/realms/{p.REALM}'
    groups = p.http(prefix+'/groups?search=resume-viewers&exact=true', token=token)
    if not groups:
        p.http(prefix+'/groups','POST',{'name':'resume-viewers'},token)
        groups = p.http(prefix+'/groups?search=resume-viewers&exact=true',token=token)
    client = {'clientId':'resume-web','name':'Resume website','protocol':'openid-connect',
              'enabled':True,'publicClient':False,'standardFlowEnabled':True,
              'directAccessGrantsEnabled':False,'implicitFlowEnabled':False,'serviceAccountsEnabled':False,
              'secret':data['client_secret'],'redirectUris':[p.BASE+'/oauth2/callback'], 'webOrigins':[p.BASE],
              'attributes':{'pkce.code.challenge.method':'S256'},
              'defaultClientScopes':['profile','email','roles','groups'],
              'protocolMappers':[
                {'name':'groups','protocol':'openid-connect','protocolMapper':'oidc-group-membership-mapper',
                 'config':{'claim.name':'groups','full.path':'false','id.token.claim':'true',
                           'access.token.claim':'true','userinfo.token.claim':'true'}},
                {'name':'resume-audience','protocol':'openid-connect','protocolMapper':'oidc-audience-mapper',
                 'config':{'included.client.audience':'resume-web','id.token.claim':'true','access.token.claim':'true'}}]}
    clients = p.http(prefix+'/clients?clientId=resume-web',token=token)
    if clients:
        p.http(prefix+'/clients/'+clients[0]['id'],'PUT',client,token)
    else:
        p.http(prefix+'/clients','POST',client,token)
    users = p.http(prefix+'/users?username=viewer&exact=true',token=token)
    if not users:
        p.http(prefix+'/users','POST',{'username':'viewer','enabled':True,'email':'viewer@interview.invalid',
              'emailVerified':True,'firstName':'Resume','lastName':'Viewer',
              'credentials':[{'type':'password','value':data['viewer_password'],'temporary':False}]},token)
        users=p.http(prefix+'/users?username=viewer&exact=true',token=token)
    for name in ['viewer','operator']:
        user=p.http(prefix+f'/users?username={name}&exact=true',token=token)[0]
        p.http(prefix+f'/users/{user["id"]}/groups/{groups[0]["id"]}','PUT',token=token)
    p.apply(p.make_secret('resume-auth','resume',{'client-secret':data['client_secret'],'cookie-secret':data['cookie_secret']}))
    p.apply({'apiVersion':'v1','kind':'ConfigMap','metadata':{'name':'interview-ca','namespace':'resume'},
             'data':{'ca.crt':(p.STATE/'ca.crt').read_text()}})
    print('Resume OIDC client and viewer role configured.',flush=True)


def seed_content(replace=False):
    resources=list(yaml.safe_load_all((ROOT/'gitops/resources.yaml').read_text()))
    pvc=next(o for o in resources if o['kind']=='PersistentVolumeClaim')
    pvc['metadata']['namespace']='resume'
    p.apply(pvc)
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


def application():
    p.apply({'apiVersion':'argoproj.io/v1alpha1','kind':'AppProject',
      'metadata':{'name':'resume','namespace':'argocd'},'spec':{
        'sourceRepos':[p.CONFIG['repository']],
        'destinations':[{'server':'https://kubernetes.default.svc','namespace':'resume'}],
        'clusterResourceWhitelist':[],
        'namespaceResourceWhitelist':[{'group':g,'kind':k} for g,k in [
          ('','ServiceAccount'),('','ConfigMap'),('','Service'),('','PersistentVolumeClaim'),
          ('apps','Deployment'),('networking.k8s.io','NetworkPolicy'),
          ('cilium.io','CiliumNetworkPolicy'),('gateway.networking.k8s.io','HTTPRoute')]]}})
    p.apply({'apiVersion':'argoproj.io/v1alpha1','kind':'Application',
      'metadata':{'name':'resume','namespace':'argocd'},'spec':{
        'project':'resume','source':{'repoURL':p.CONFIG['repository'],'targetRevision':BRANCH,
                                   'path':'gitops/vagrant/resume'},
        'destination':{'server':'https://kubernetes.default.svc','namespace':'resume'},
        'syncPolicy':{'automated':{'prune':True,'selfHeal':True},
                      'syncOptions':['ApplyOutOfSyncOnly=true'],
                      'retry':{'limit':5,'backoff':{'duration':'5s','factor':2,'maxDuration':'1m'}}}}})
    wait_json(['-n','argocd','get','application','resume'],
      lambda v:v.get('status',{}).get('sync',{}).get('status')=='Synced' and
               v.get('status',{}).get('health',{}).get('status')=='Healthy','Argo CD resume application',600)


def export_access(data):
    access=json.loads((p.STATE/'web-access.json').read_text())
    dashboard=json.loads(p.kubectl('-n','rook-ceph','get','secret','rook-ceph-dashboard-password','-o','json',capture=True))
    access.update({'resume_url':p.BASE+'/',
                   'resume_viewer':{'username':'viewer','password':data['viewer_password']},
                   'ceph_dashboard_url':p.BASE+'/ceph-dashboard/',
                   'ceph_admin':{'username':'admin','password':base64.b64decode(dashboard['data']['password']).decode()}})
    p.private_write(p.STATE/'web-access.json',json.dumps(access,indent=2)+'\n')
    print('Resume: '+access['resume_url'],flush=True)
    print('Ceph Dashboard: '+access['ceph_dashboard_url'],flush=True)
    print('Credentials updated in the private web-access.json file.',flush=True)


def main():
    p.kubectl('wait','node','--all','--for=condition=Ready','--timeout=300s')
    p.apply([{'apiVersion':'v1','kind':'Namespace','metadata':{'name':name,'labels':{
        'lab.interview/web-exposed':'true','app.kubernetes.io/managed-by':'interview-lab',
        'pod-security.kubernetes.io/enforce':'privileged' if name=='rook-ceph' else 'restricted'}}}
        for name in ['rook-ceph','resume']])
    data=credentials()
    identity(data)
    storage()
    from monitoring import install as install_monitoring
    install_monitoring()
    seed_content()
    application()
    export_access(data)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--storage-only',action='store_true')
    args=parser.parse_args()
    if args.storage_only:
        os.umask(0o077)
        STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
        p.apply({'apiVersion':'v1','kind':'Namespace','metadata':{'name':'rook-ceph','labels':{
            'lab.interview/web-exposed':'true','pod-security.kubernetes.io/enforce':'privileged'}}})
        storage()
    else:
        main()
