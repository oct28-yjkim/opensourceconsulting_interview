"""Configure website identity/content and let Argo CD deploy the application."""
import base64
import hashlib
import json
import os
import secrets

import yaml
from common import ROOT, p, wait_json, verify_stage

BRANCH = p.CONFIG.get('git_revision', 'codex/vagrant-lab')
STATE = p.STATE / 'resume'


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
    source={'repoURL':p.CONFIG['repository'],'targetRevision':BRANCH,
            'path':p.CONFIG.get('gitops_path','gitops/vagrant/resume')}
    if p.CONFIG.get('gitops_patches'):
        source['kustomize']={'patches':p.CONFIG['gitops_patches']}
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
        'project':'resume','source':source,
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
                   'ceph_dashboard_url':p.CONFIG.get('ceph_dashboard_url',p.BASE+'/ceph-dashboard')+'/',
                   'ceph_admin':{'username':'admin','password':base64.b64decode(dashboard['data']['password']).decode()}})
    p.private_write(p.STATE/'web-access.json',json.dumps(access,indent=2)+'\n')
    print('Resume: '+access['resume_url'],flush=True)
    print('Ceph Dashboard: '+access['ceph_dashboard_url'],flush=True)
    print('Credentials updated in the private web-access.json file.',flush=True)


def main():
    verify_stage('storage')
    verify_stage('platform')
    p.apply({'apiVersion':'v1','kind':'Namespace','metadata':{'name':'resume','labels':{
        'lab.interview/web-exposed':'true','app.kubernetes.io/managed-by':'interview-lab',
        'pod-security.kubernetes.io/enforce':'restricted'}}})
    data=credentials()
    identity(data)
    seed_content()
    application()
    export_access(data)


if __name__=='__main__':
    main()
