# 역할: Secret·TLS·Argo CD·상위 앱 bootstrap
# 실행: lab cluster 마지막 또는 lab bootstrap → Bastion
# 입출력·영향: lab.json·config.yaml·기존 state → 디스크 검사·인증 준비·GitOps 시작
"""Kubespray 이후 비밀정보·Argo CD·상위 Application만 준비한다. 서비스 설치는 Argo CD가 수행한다."""
import base64
import datetime as dt
import hashlib
import ipaddress
import json
import os
import pathlib
import secrets
import subprocess
import time
import urllib.request

import bcrypt
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

ROOT = pathlib.Path(__file__).resolve().parent
PAYLOAD = ROOT.parent
STATE = pathlib.Path.home() / '.local/share/interview-lab/web'
KUBECTL = str(pathlib.Path.home() / '.local/bin/kubectl')
CONFIG = yaml.safe_load((ROOT / 'config.yaml').read_text())
LAB = json.loads((PAYLOAD / 'lab.json').read_text())
EDGE = LAB['nodes']['worker1']['ip']
BASE = f'https://{EDGE}:{CONFIG["gateway_port"]}'
REALM = CONFIG['realm']


# 외부 명령 실행. 실패하면 여기서 중단한다.
def command(args, data=None, capture=False):
    result = subprocess.run(args, input=data, text=True, capture_output=capture, check=False)
    if result.returncode:
        raise RuntimeError(f'Command failed ({args[0]}): {result.stderr if capture else result.returncode}')
    return result.stdout if capture else None


# Bastion에 설치한 kubectl을 호출한다.
def kubectl(*args, data=None, capture=False):
    return command([KUBECTL, *args], data, capture)


# Python 사전을 YAML로 바꿔 Kubernetes에 적용한다.
def apply(objects):
    if isinstance(objects, dict):
        objects = [objects]
    kubectl('apply', '--server-side', '--field-manager=interview-platform', '-f', '-',
            data=yaml.safe_dump_all(objects, sort_keys=False))


# 비밀번호와 개인키는 소유자만 읽고 쓸 수 있게 저장한다.
def private_write(path, text):
    path.write_text(text)
    path.chmod(0o600)


# 처음 한 번 비밀번호를 만들고 이후 설치에서는 같은 값을 사용한다.
def ensure_state():
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    STATE.chmod(0o700)
    path = STATE / 'secrets.json'
    if path.exists():
        return json.loads(path.read_text())
    # Do not regenerate DB credentials if the state was lost but a cluster exists.
    existing = kubectl('-n', 'keycloak', 'get', 'secret', 'platform-credentials',
                       '--ignore-not-found', '-o', 'name', capture=True)
    if existing.strip():
        raise RuntimeError('Credential state missing; restore secrets.json before reinstalling')
    data = {name: secrets.token_urlsafe(30) for name in (
        'postgres_admin_password', 'keycloak_db_password', 'keycloak_bootstrap_password',
        'keycloak_admin_password', 'operator_password', 'argocd_admin_password', 'oidc_client_secret')}
    private_write(path, json.dumps(data, indent=2) + '\n')
    return data


# 로컬 CA와 IP용 HTTPS 인증서를 만든다. 기존 인증서는 유효성을 확인한다.
def ensure_certificates():
    cert_path = STATE / 'gateway.crt'
    if cert_path.exists():
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        assert cert.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1), \
            'Gateway certificate expires soon; renew certificates before continuing'
        assert x509.IPAddress(ipaddress.ip_address(EDGE)) in cert.extensions.get_extension_for_class(
            x509.SubjectAlternativeName).value, 'Gateway IP changed; reissue certificate'
        return
    assert not (STATE / 'ca.key').exists(), 'Incomplete certificate state; inspect before replacing'
    now = dt.datetime.now(dt.timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Interview Vagrant Local CA')])
    ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=365))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .sign(ca_key, hashes.SHA256()))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, EDGE)]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=90))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([
                x509.IPAddress(ipaddress.ip_address(EDGE)), x509.IPAddress(ipaddress.ip_address('127.0.0.1')),
                x509.DNSName('localhost')]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), critical=True)
            .sign(ca_key, hashes.SHA256()))
    for path, obj in [('ca.key', ca_key), ('gateway.key', key)]:
        private_write(STATE / path, obj.private_bytes(serialization.Encoding.PEM,
                      serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())
    (STATE / 'ca.crt').write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    cert_path.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))


# 비밀번호를 Kubernetes Secret 형식으로 만든다. base64는 암호화가 아니다.
def make_secret(name, namespace, values, secret_type='Opaque', labels=None):
    return {'apiVersion': 'v1', 'kind': 'Secret',
            'metadata': {'name': name, 'namespace': namespace, 'labels': labels or {}},
            'type': secret_type,
            'data': {k: base64.b64encode(v.encode()).decode() for k, v in values.items()}}


# 고정 버전의 공식 Argo CD YAML에 자원량·경로·Keycloak 로그인 설정을 넣는다.
def install_argocd(credentials):
    version = CONFIG['argocd_version']
    cache = STATE / f'argocd-{version}.yaml'
    if not cache.exists():
        url = f'https://raw.githubusercontent.com/argoproj/argo-cd/{version}/manifests/install.yaml'
        with urllib.request.urlopen(url, timeout=60) as response:
            cache.write_bytes(response.read())
    assert hashlib.sha256(cache.read_bytes()).hexdigest() == CONFIG['argocd_manifest_sha256'], \
        'Argo CD upstream manifest checksum mismatch'
    objects = list(yaml.safe_load_all(cache.read_text()))
    resources = {
        'argocd-application-controller': ('100m', '256Mi', '1Gi'),
        'argocd-repo-server': ('50m', '128Mi', '512Mi'),
        'argocd-server': ('50m', '128Mi', '512Mi'),
        'argocd-redis': ('25m', '32Mi', '128Mi')}
    output, unused = [], []
    for obj in objects:
        if not obj:
            continue
        kind, name = obj['kind'], obj['metadata']['name']
        if any(name.startswith(prefix) for prefix in ('argocd-dex-', 'argocd-notifications-', 'argocd-applicationset-')):
            unused.append({'apiVersion':obj['apiVersion'],'kind':kind,'metadata':{
                'name':name, **({} if kind.startswith('Cluster') else {'namespace':'argocd'})}})
            continue
        if kind not in {'CustomResourceDefinition', 'ClusterRole', 'ClusterRoleBinding'}:
            obj['metadata']['namespace'] = 'argocd'
        if kind in {'Deployment', 'StatefulSet'}:
            pod = obj['spec']['template']['spec']
            pod['nodeSelector'] = {'kubernetes.io/hostname': 'worker1'}
            obj['spec']['replicas'] = 1
            cpu, memory, limit = resources[name]
            for container in pod['containers']:
                container['resources'] = {'requests': {'cpu': cpu, 'memory': memory},
                                           'limits': {'memory': limit}}
                if name == 'argocd-server':
                    for probe in ['livenessProbe', 'readinessProbe']:
                        container[probe]['httpGet']['path'] = '/argocd' + container[probe]['httpGet']['path']
        if kind == 'ConfigMap' and name == 'argocd-cmd-params-cm':
            obj['data'] = {'server.insecure': 'true', 'server.rootpath': '/argocd',
                           'server.basehref': '/argocd'}
        if kind == 'ConfigMap' and name == 'argocd-cm':
            oidc = {'name': 'Keycloak', 'issuer': f'{BASE}/auth/realms/{REALM}',
                    'clientID': 'argocd', 'clientSecret': '$oidc.keycloak.clientSecret',
                    'requestedScopes': ['openid', 'profile', 'email', 'groups'],
                    'rootCA': (STATE / 'ca.crt').read_text()}
            obj['data'] = {'url': BASE + '/argocd', 'oidc.config': yaml.safe_dump(oidc),
                           'admin.enabled': 'true', 'users.anonymous.enabled': 'false'}
            obj['data'].update(yaml.safe_load((ROOT / 'health.yaml').read_text()))
        if kind == 'ConfigMap' and name == 'argocd-rbac-cm':
            obj['data'] = {'policy.default': 'role:no-access',
                           'policy.csv': 'g, argocd-admins, role:admin\n', 'scopes': '[groups]'}
        output.append(obj)
    # Seed bootstrap credentials before the server can generate an initial password.
    existing = kubectl('-n', 'argocd', 'get', 'secret', 'argocd-secret', '--ignore-not-found',
                       '-o', 'json', capture=True)
    existing = json.loads(existing) if existing.strip() else None
    values = {'oidc.keycloak.clientSecret': credentials['oidc_client_secret']}
    if not existing or 'admin.password' not in existing.get('data', {}):
        values['admin.password'] = bcrypt.hashpw(credentials['argocd_admin_password'].encode(),
                                                bcrypt.gensalt()).decode()
        values['admin.passwordMtime'] = dt.datetime.now(dt.timezone.utc).isoformat()
    secret = make_secret('argocd-secret', 'argocd', values,
                         labels={'app.kubernetes.io/part-of': 'argocd'})
    if existing:
        kubectl('-n', 'argocd', 'patch', 'secret', 'argocd-secret', '--type=merge',
                '--patch-file=/dev/stdin', data=json.dumps({'data': secret['data']}))
    else:
        kubectl('create', '-f', '-', data=json.dumps(secret))
    apply(output)
    # 실행하지 않는 Dex·ApplicationSet·Notifications의 기본 부가 리소스를 남기지 않는다.
    kubectl('delete','--ignore-not-found','--wait=false','-f','-',data=yaml.safe_dump_all(unused))
    apply(make_secret('interview-repository', 'argocd', {'type': 'git', 'url': CONFIG['repository']},
                      labels={'argocd.argoproj.io/secret-type': 'repository'}))


# resume의 기존 비밀번호를 유지한다. 재설치로 인증정보를 바꾸지 않는다.
def resume_credentials():
    directory = STATE / 'resume'
    directory.mkdir(mode=0o700, exist_ok=True)
    target = directory / 'secrets.json'
    if target.exists():
        return json.loads(target.read_text())
    if kubectl('-n','resume','get','secret','resume-auth','--ignore-not-found','-o','name',capture=True).strip():
        raise RuntimeError('Restore resume/secrets.json before reinstalling')
    data = {'client_secret':secrets.token_urlsafe(32), 'viewer_password':secrets.token_urlsafe(24),
            'cookie_secret':base64.urlsafe_b64encode(os.urandom(32)).decode()}
    private_write(target,json.dumps(data,indent=2)+'\n')
    return data


def projects():
    repository = CONFIG['repository']
    specs = {
        'bootstrap': {'sourceRepos':[repository],
            'destinations':[{'server':'https://kubernetes.default.svc','namespace':'argocd'}],
            'clusterResourceWhitelist':[],
            'namespaceResourceWhitelist':[{'group':'argoproj.io','kind':'Application'}]},
        'platform': {'sourceRepos':[repository,'https://charts.rook.io/release','https://ceph.github.io/ceph-csi-operator'],
            'destinations':[{'server':'https://kubernetes.default.svc','namespace':n}
                            for n in ['rook-ceph','keycloak','platform-gateway','argocd']],
            'clusterResourceWhitelist':[{'group':g,'kind':k} for g,k in [
                ('apiextensions.k8s.io','CustomResourceDefinition'),('rbac.authorization.k8s.io','ClusterRole'),
                ('rbac.authorization.k8s.io','ClusterRoleBinding'),('storage.k8s.io','StorageClass')]],
            'namespaceResourceWhitelist':[{'group':g,'kind':k} for g,k in [
                ('','Service'),('','ConfigMap'),('','ServiceAccount'),('','PersistentVolumeClaim'),
                ('apps','Deployment'),('apps','StatefulSet'),('apps','DaemonSet'),('batch','Job'),
                ('rbac.authorization.k8s.io','Role'),('rbac.authorization.k8s.io','RoleBinding'),
                ('networking.k8s.io','NetworkPolicy'),('cilium.io','CiliumNetworkPolicy'),
                ('gateway.networking.k8s.io','Gateway'),('gateway.networking.k8s.io','HTTPRoute'),
                ('ceph.rook.io','CephCluster'),('ceph.rook.io','CephBlockPool'),
                ('csi.ceph.io','Driver'),('csi.ceph.io','OperatorConfig')]]},
        'resume': {'sourceRepos':[repository],
            'destinations':[{'server':'https://kubernetes.default.svc','namespace':'resume'}],
            'clusterResourceWhitelist':[],
            'namespaceResourceWhitelist':[{'group':g,'kind':k} for g,k in [
                ('','ServiceAccount'),('','ConfigMap'),('','Service'),('','PersistentVolumeClaim'),
                ('apps','Deployment'),('batch','Job'),('networking.k8s.io','NetworkPolicy'),
                ('cilium.io','CiliumNetworkPolicy'),('gateway.networking.k8s.io','HTTPRoute')]]}}
    for name,spec in specs.items():
        apply({'apiVersion':'argoproj.io/v1alpha1','kind':'AppProject',
               'metadata':{'name':name,'namespace':'argocd'},'spec':spec})


# 전용 디스크를 읽기 전용 검사한다. 이 함수는 디스크를 초기화하지 않는다.
def checked_disk():
    ssh = ['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=15',
           '-i',str(pathlib.Path.home()/'.ssh/interview-lab')]
    disk = command(ssh+['vagrant@'+EDGE, 'sudo python3 - '+str(LAB['nodes']['worker1']['data_disk_gb'])],
                   (PAYLOAD/'resume/check-ceph-disk.py').read_text(),capture=True).strip()
    if not disk.startswith('/dev/disk/by-id/ata-VBOX_HARDDISK_VB'):
        raise RuntimeError('Unexpected Ceph disk; refusing to install')
    for node in ['cp1','worker1','worker2']:
        target='vagrant@'+LAB['nodes'][node]['ip']
        command(ssh+[target,'sudo bash -s'],(PAYLOAD/'time-sync.sh').read_text())
        if node!='cp1':
            command(ssh+[target,'sudo modprobe rbd'])
    return disk


def wait_application(name, seconds=2400):
    deadline = time.monotonic()+seconds
    while time.monotonic()<deadline:
        app=json.loads(kubectl('-n','argocd','get','application',name,'-o','json',capture=True))
        status=app.get('status',{})
        operation=status.get('operationState',{})
        if (status.get('sync',{}).get('status')=='Synced' and status.get('health',{}).get('status')=='Healthy'
                and operation.get('phase')=='Succeeded'):
            print('Ready: '+name,flush=True)
            return
        if operation.get('phase') in ['Failed','Error']:
            raise RuntimeError(name+' sync failed: '+operation.get('message','inspect Argo CD'))
        time.sleep(5)
    raise RuntimeError('Timed out: '+name+'; inspect kubectl -n argocd get applications')


def main():
    command(['sudo','bash',str(PAYLOAD/'time-sync.sh')])
    disk=checked_disk()
    kubectl('wait','nodes','--all','--for=condition=Ready','--timeout=120s')
    # 이전 DB를 다른 PVC로 조용히 바꾸지 않는다.
    current=kubectl('-n','keycloak','get','statefulset','postgres','--ignore-not-found','-o','json',capture=True)
    if current.strip():
        volumes=json.loads(current)['spec']['template']['spec']['volumes']
        assert next(v for v in volumes if v['name']=='data')['persistentVolumeClaim']['claimName']=='postgres-data-ceph'
    for namespace in ['argocd','rook-ceph','keycloak','platform-gateway','resume']:
        labels={'lab.interview/web-exposed':'true','app.kubernetes.io/managed-by':'interview-lab'}
        if namespace in ['rook-ceph','resume']:
            labels['pod-security.kubernetes.io/enforce']='privileged' if namespace=='rook-ceph' else 'restricted'
        apply({'apiVersion':'v1','kind':'Namespace','metadata':{'name':namespace,'labels':labels}})
    credentials=ensure_state()
    resume=resume_credentials()
    ensure_certificates()
    apply(make_secret('platform-credentials','keycloak',{k:credentials[k] for k in
        ['postgres_admin_password','keycloak_db_password','keycloak_bootstrap_password']}))
    apply(make_secret('platform-tls','platform-gateway',{'tls.crt':(STATE/'gateway.crt').read_text(),
        'tls.key':(STATE/'gateway.key').read_text()},'kubernetes.io/tls'))
    identity={k:v for k,v in {**credentials,**resume}.items() if k in [
        'keycloak_admin_password','keycloak_bootstrap_password','operator_password',
        'oidc_client_secret','client_secret','viewer_password']}
    apply(make_secret('identity-bootstrap','keycloak',{'credentials.json':json.dumps(identity),
        'ca.crt':(STATE/'ca.crt').read_text()}))
    apply(make_secret('resume-auth','resume',{'client-secret':resume['client_secret'],'cookie-secret':resume['cookie_secret']}))
    apply({'apiVersion':'v1','kind':'ConfigMap','metadata':{'name':'interview-ca','namespace':'resume'},
           'data':{'ca.crt':(STATE/'ca.crt').read_text()}})
    install_argocd(credentials)
    for kind,name in [('statefulset','argocd-application-controller'),('deployment','argocd-repo-server'),
                      ('deployment','argocd-redis'),('deployment','argocd-server')]:
        kubectl('-n','argocd','rollout','status',kind+'/'+name,'--timeout=600s')
    projects()
    # 상위 Application의 wave 10=platform, wave 20=resume. 서비스 설치는 Argo CD가 수행한다.
    apply({'apiVersion':'argoproj.io/v1alpha1','kind':'Application',
        'metadata':{'name':'lab','namespace':'argocd'},'spec':{
            'project':'bootstrap','source':{'repoURL':CONFIG['repository'],'targetRevision':'codex/vagrant-lab',
                'path':'gitops/bootstrap','helm':{'parameters':[{'name':'cephDisk','value':disk}]}},
            'destination':{'server':'https://kubernetes.default.svc','namespace':'argocd'},
            'syncPolicy':{'automated':{'prune':False,'selfHeal':True},'syncOptions':['ServerSideApply=true'],
                          'retry':{'limit':5,'backoff':{'duration':'10s','factor':2,'maxDuration':'2m'}}}}})
    print('Argo CD is deploying platform -> resume. Watch: kubectl -n argocd get applications -w',flush=True)
    wait_application('lab')
    dashboard=json.loads(kubectl('-n','rook-ceph','get','secret','rook-ceph-dashboard-password','-o','json',capture=True))
    access={'argocd_url':BASE+'/argocd/','keycloak_admin_url':BASE+'/auth/admin/master/console/',
        'argocd_local':{'username':'admin','password':credentials['argocd_admin_password']},
        'keycloak_admin':{'username':'lab-admin','password':credentials['keycloak_admin_password']},
        'argocd_keycloak_login':{'username':'operator','password':credentials['operator_password']},
        'resume_url':BASE+'/','resume_viewer':{'username':'viewer','password':resume['viewer_password']},
        'ceph_dashboard_url':BASE+'/ceph-dashboard/',
        'ceph_admin':{'username':'admin','password':base64.b64decode(dashboard['data']['password']).decode()}}
    private_write(STATE/'web-access.json',json.dumps(access,indent=2)+'\n')
    print('Ready: '+BASE+' (credentials retained in private web-access.json)',flush=True)


if __name__=='__main__':
    main()
