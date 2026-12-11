# 역할: 공통 Secret·환경별 TLS·Argo CD·상위 앱 bootstrap
# 실행: lab.sh aws bootstrap → Bastion
# 입출력·영향: 환경 lab·config·기존 state → 전용 디스크·인증 준비·GitOps 시작
"""Bootstrap environment Secrets, Argo CD and the root Application; Argo CD owns services."""
import base64
import atexit
import datetime as dt
import hashlib
import ipaddress
import json
import os
import pathlib
import secrets
import ssl
import socket
import subprocess
import time
import urllib.error
import urllib.parse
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
BASE = CONFIG.get('public_url', f'https://{EDGE}:{CONFIG["gateway_port"]}')
REALM = CONFIG['realm']
_FORWARDS = {}


def ensure_port_forward(namespace, service, local_port, target_port):
    if local_port in _FORWARDS and _FORWARDS[local_port].poll() is None:
        return
    process = subprocess.Popen([KUBECTL, '-n', namespace, 'port-forward', service,
        f'{local_port}:{target_port}', '--address=127.0.0.1'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _FORWARDS[local_port] = process
    atexit.register(process.terminate)
    for _ in range(100):
        time.sleep(0.2)
        if process.poll() is not None:
            raise RuntimeError(f'Management port-forward failed: {namespace}/{service}')
        try:
            with socket.create_connection(('127.0.0.1', local_port), timeout=0.2):
                return
        except OSError:
            pass
    process.terminate()
    raise RuntimeError('Management port-forward did not become ready')


def command(args, data=None, capture=False):
    result = subprocess.run(args, input=data, text=True, capture_output=capture, check=False)
    if result.returncode:
        raise RuntimeError(f'Command failed ({args[0]}): {result.stderr if capture else result.returncode}')
    return result.stdout if capture else None


def kubectl(*args, data=None, capture=False):
    return command([KUBECTL, *args], data, capture)


def apply(objects):
    if isinstance(objects, dict):
        objects = [objects]
    kubectl('apply', '--server-side', '--field-manager=interview-platform', '-f', '-',
            data=yaml.safe_dump_all(objects, sort_keys=False))


def private_write(path, text):
    path.write_text(text)
    path.chmod(0o600)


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


def ensure_certificates():
    if CONFIG.get('tls_mode') == 'public':
        secret = json.loads(kubectl('-n', 'platform-gateway', 'get', 'secret', 'platform-tls', '-o', 'json', capture=True))
        for field, filename in [('tls.crt', 'gateway.crt'), ('tls.key', 'gateway.key')]:
            private_write(STATE / filename, base64.b64decode(secret['data'][field]).decode())
        certificate = x509.load_pem_x509_certificate((STATE / 'gateway.crt').read_bytes())
        assert certificate.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
        assert x509.IPAddress(ipaddress.ip_address(urllib.parse.urlsplit(BASE).hostname)) in certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        (STATE / 'ca.crt').write_bytes(pathlib.Path(ssl.get_default_verify_paths().cafile).read_bytes())
        return
    # Address migration renews only the leaf certificate, retaining the trusted CA.
    hostname = urllib.parse.urlsplit(BASE).hostname
    try:
        address = x509.IPAddress(ipaddress.ip_address(hostname))
    except ValueError:
        address = x509.DNSName(hostname)
    now = dt.datetime.now(dt.timezone.utc)
    cert_path, key_path = STATE / 'gateway.crt', STATE / 'gateway.key'
    if cert_path.exists() and key_path.exists():
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        if cert.not_valid_after_utc > now + dt.timedelta(days=1) and address in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value:
            return
    ca_path, ca_key_path = STATE / 'ca.crt', STATE / 'ca.key'
    assert ca_path.exists() == ca_key_path.exists(), 'Incomplete CA state; restore before renewing'
    if ca_path.exists():
        ca = x509.load_pem_x509_certificate(ca_path.read_bytes())
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        assert ca.not_valid_after_utc > now + dt.timedelta(days=2), 'Local CA needs renewal'
        assert ca.public_key().public_numbers() == ca_key.public_key().public_numbers(), 'CA key mismatch'
    else:
        assert not cert_path.exists() and not key_path.exists(), 'Leaf exists without its CA; restore CA state'
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Interview Vagrant Local CA')])
        ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
              .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
              .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=365))
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
              .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
              .sign(ca_key, hashes.SHA256()))
        private_write(ca_key_path, ca_key.private_bytes(serialization.Encoding.PEM,
                      serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())
        ca_path.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    if cert_path.exists() or key_path.exists():
        history = STATE / 'certificate-history' / now.strftime('%Y%m%dT%H%M%S%fZ')
        history.mkdir(parents=True, mode=0o700)
        for old in (cert_path, key_path):
            if old.exists():
                private_write(history / old.name, old.read_text())
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(min(now + dt.timedelta(days=90), ca.not_valid_after_utc))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([address, x509.IPAddress(ipaddress.ip_address('127.0.0.1')),
                x509.DNSName('localhost')]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), critical=True)
            .sign(ca_key, hashes.SHA256()))
    private_write(key_path, key.private_bytes(serialization.Encoding.PEM,
                  serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())
    cert_path.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))


def make_secret(name, namespace, values, secret_type='Opaque', labels=None):
    return {'apiVersion': 'v1', 'kind': 'Secret',
            'metadata': {'name': name, 'namespace': namespace, 'labels': labels or {}},
            'type': secret_type,
            'data': {k: base64.b64encode(v.encode()).decode() for k, v in values.items()}}


def assert_postgres_storage():
    storage = kubectl('get','storageclass','rook-resume-rbd','--ignore-not-found','-o','json',capture=True)
    if storage.strip():
        assert json.loads(storage)['provisioner']=='rook-ceph.rbd.csi.ceph.com'
    existing=kubectl('-n','keycloak','get','statefulset','postgres','--ignore-not-found','-o','json',capture=True)
    if existing.strip():
        pod=json.loads(existing)['spec']['template']['spec']
        claim=next(v for v in pod['volumes'] if v['name']=='data')['persistentVolumeClaim']['claimName']
        if claim!='postgres-data-ceph':
            raise RuntimeError('Existing PostgreSQL uses another PVC; migrate its data before GitOps adoption')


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
                    'logoutURL': f'{BASE}/auth/realms/{REALM}/protocol/openid-connect/logout'
                                 '?id_token_hint={{token}}&post_logout_redirect_uri={{logoutRedirectURL}}',
                    'rootCA': (STATE / 'ca.crt').read_text()}
            obj['data'] = {'url': BASE + '/argocd', 'oidc.config': yaml.safe_dump(oidc),
                           'admin.enabled': 'true', 'users.anonymous.enabled': 'false',
                           'application.resourceTrackingMethod': 'annotation'}
            obj['data'].update(yaml.safe_load((ROOT/'health.yaml').read_text()))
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
    kubectl('delete','--ignore-not-found','--wait=false','-f','-',data=yaml.safe_dump_all(unused))
    apply(make_secret('interview-repository', 'argocd', {'type': 'git', 'url': CONFIG['repository']},
                      labels={'argocd.argoproj.io/secret-type': 'repository'}))


def http(path, method='GET', body=None, token=None, form=False):
    headers = {}
    base = BASE
    if path.startswith('/auth/') and CONFIG.get('keycloak_admin_url'):
        ensure_port_forward('keycloak', 'svc/keycloak', 18081, 8080)
        base = CONFIG['keycloak_admin_url']
        headers.update({'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': urllib.parse.urlsplit(BASE).netloc,
                        'X-Forwarded-Port': str(CONFIG['gateway_port'])})
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
        data = urllib.parse.urlencode(body).encode() if form else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, context=ssl.create_default_context(cafile=str(STATE / 'ca.crt')),
                                timeout=30) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def login(username, password):
    return http('/auth/realms/master/protocol/openid-connect/token', 'POST',
                {'grant_type': 'password', 'client_id': 'admin-cli',
                 'username': username, 'password': password}, form=True)['access_token']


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
    # Project whitelists also filter workload children in the UI and Pod log selection.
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
                ('rbac.authorization.k8s.io','ClusterRoleBinding'),('storage.k8s.io','StorageClass'),
                ('cilium.io','CiliumLoadBalancerIPPool'),('cilium.io','CiliumL2AnnouncementPolicy'),
                ('gateway.networking.k8s.io','GatewayClass')]],
            'namespaceResourceWhitelist':[{'group':g,'kind':k} for g,k in [
                ('','Pod'),('apps','ReplicaSet'),
                ('','Service'),('','ConfigMap'),('','ServiceAccount'),('','PersistentVolumeClaim'),
                ('apps','Deployment'),('apps','StatefulSet'),('apps','DaemonSet'),('batch','Job'),('batch','CronJob'),
                ('rbac.authorization.k8s.io','Role'),('rbac.authorization.k8s.io','RoleBinding'),
                ('networking.k8s.io','NetworkPolicy'),('cilium.io','CiliumNetworkPolicy'),
                ('cilium.io','CiliumGatewayClassConfig'),
                ('gateway.networking.k8s.io','Gateway'),('gateway.networking.k8s.io','HTTPRoute'),
                ('ceph.rook.io','CephCluster'),('ceph.rook.io','CephBlockPool'),
                ('csi.ceph.io','Driver'),('csi.ceph.io','OperatorConfig')]]},
        'resume': {'sourceRepos':[repository],
            'destinations':[{'server':'https://kubernetes.default.svc','namespace':'resume'}],
            'clusterResourceWhitelist':[],
            'namespaceResourceWhitelist':[{'group':g,'kind':k} for g,k in [
                ('','Pod'),('apps','ReplicaSet'),
                ('','ServiceAccount'),('','ConfigMap'),('','Service'),('','PersistentVolumeClaim'),
                ('apps','Deployment'),('batch','Job'),('networking.k8s.io','NetworkPolicy'),
                ('cilium.io','CiliumNetworkPolicy'),('gateway.networking.k8s.io','HTTPRoute')]]}}
    for name,spec in specs.items():
        apply({'apiVersion':'argoproj.io/v1alpha1','kind':'AppProject',
               'metadata':{'name':name,'namespace':'argocd'},'spec':spec})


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


def checked_disk():
    assert LAB['environment'] in ('aws', 'vagrant')
    ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=15',
         '-i',LAB.get('ssh_key',str(pathlib.Path.home()/'.ssh/interview-lab'))]
    target=LAB.get('ssh_user','ubuntu')+'@'+EDGE
    disk=command(ssh+[target,'sudo python3 - '+str(LAB['nodes']['worker1']['data_disk_gb'])+' '+LAB.get('ceph_volume_id','')],
                 (PAYLOAD/'resume/check-ceph-disk.py').read_text(),capture=True).strip()
    prefix = 'nvme-Amazon_Elastic_Block_Store_' if LAB['environment']=='aws' else 'ata-VBOX_HARDDISK_VB'
    assert disk.startswith('/dev/disk/by-id/'+prefix)
    for node in ('cp1','worker1','worker2'):
        remote=LAB.get('ssh_user','ubuntu')+'@'+LAB['nodes'][node]['ip']
        if LAB['environment']=='vagrant':
            command(ssh+[remote,'sudo bash -s'], (PAYLOAD/'time-sync.sh').read_text())
        assert command(ssh+[remote,'timedatectl show -p NTPSynchronized --value'],capture=True).strip()=='yes', 'Node clock is not synchronized'
        if node!='cp1':
            command(ssh+[remote,'sudo modprobe rbd'])
    return disk


def main():
    disk=checked_disk()
    kubectl('wait','nodes','--all','--for=condition=Ready','--timeout=120s')
    assert_postgres_storage()
    for namespace in ('argocd','rook-ceph','keycloak','platform-gateway','resume'):
        labels={'lab.interview/web-exposed':'true','app.kubernetes.io/managed-by':'interview-lab'}
        if namespace in ('rook-ceph','resume'):
            labels['pod-security.kubernetes.io/enforce']='privileged' if namespace=='rook-ceph' else 'restricted'
        apply({'apiVersion':'v1','kind':'Namespace','metadata':{'name':namespace,'labels':labels}})
    credentials=ensure_state()
    resume=resume_credentials()
    existing_tls=kubectl('-n','platform-gateway','get','secret','platform-tls','--ignore-not-found','-o','name',capture=True)
    if CONFIG['tls_mode']=='public' and not existing_tls.strip():
        command([str(PAYLOAD/'.venv/bin/python'),str(PAYLOAD/'aws/certificates.py'),'--bootstrap'])
    ensure_certificates()
    if CONFIG['tls_mode']=='local':
        apply(make_secret('platform-tls','platform-gateway',{'tls.crt':(STATE/'gateway.crt').read_text(),
            'tls.key':(STATE/'gateway.key').read_text()},'kubernetes.io/tls'))
    apply(make_secret('platform-credentials','keycloak',{k:credentials[k] for k in
        ('postgres_admin_password','keycloak_db_password','keycloak_bootstrap_password')}))
    identity={k:v for k,v in {**credentials,**resume}.items() if k in (
        'keycloak_admin_password','keycloak_bootstrap_password','operator_password','oidc_client_secret','client_secret','viewer_password')}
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
    apply({'apiVersion':'argoproj.io/v1alpha1','kind':'Application','metadata':{'name':'lab','namespace':'argocd'},
        'spec':{'project':'bootstrap','source':{'repoURL':CONFIG['repository'],'targetRevision':CONFIG['git_revision'],
            'path':'gitops/bootstrap','helm':{'valueFiles':['../../environments/'+LAB['environment']+'/values.yaml'],
                'parameters':[{'name':'cephDisk','value':disk}]}},
            'destination':{'server':'https://kubernetes.default.svc','namespace':'argocd'},
            'syncPolicy':{'automated':{'prune':False,'selfHeal':True},'syncOptions':['ServerSideApply=true'],
                'retry':{'limit':5,'backoff':{'duration':'10s','factor':2,'maxDuration':'2m'}}}}})
    print('Argo CD owns platform -> resume; waiting for ordered sync and hooks.',flush=True)
    wait_application('lab')
    for name in ('platform','resume'):
        wait_application(name)
    dashboard=json.loads(kubectl('-n','rook-ceph','get','secret','rook-ceph-dashboard-password','-o','json',capture=True))
    access={'argocd_url':BASE+'/argocd/','keycloak_admin_url':(CONFIG.get('keycloak_admin_url') or BASE)+'/auth/admin/master/console/',
        'argocd_local':{'username':'admin','password':credentials['argocd_admin_password']},
        'keycloak_admin':{'username':'lab-admin','password':credentials['keycloak_admin_password']},
        'argocd_keycloak_login':{'username':'operator','password':credentials['operator_password']},
        'resume_url':BASE+'/','resume_viewer':{'username':'viewer','password':resume['viewer_password']},
        'ceph_dashboard_url':(CONFIG.get('ceph_dashboard_url') or BASE+'/ceph-dashboard')+'/',
        'ceph_admin':{'username':'admin','password':base64.b64decode(dashboard['data']['password']).decode()}}
    private_write(STATE/'web-access.json',json.dumps(access,indent=2)+'\n')
    print('PASS bootstrap complete; credentials and existing data retained',flush=True)


if __name__=='__main__':
    main()
