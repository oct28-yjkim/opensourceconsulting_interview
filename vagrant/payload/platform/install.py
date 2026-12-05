"""Bootstrap the local web platform. Run with /opt/interview/.venv/bin/python."""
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


def make_secret(name, namespace, values, secret_type='Opaque', labels=None):
    return {'apiVersion': 'v1', 'kind': 'Secret',
            'metadata': {'name': name, 'namespace': namespace, 'labels': labels or {}},
            'type': secret_type,
            'data': {k: base64.b64encode(v.encode()).decode() for k, v in values.items()}}


def assert_postgres_storage():
    storage = kubectl('get','storageclass','rook-resume-rbd','--ignore-not-found','-o','json',capture=True)
    if not storage.strip():
        raise RuntimeError('Ceph storage is required: run lab.ps1 storage before platform')
    assert json.loads(storage)['provisioner']=='rook-ceph.rbd.csi.ceph.com'
    existing=kubectl('-n','keycloak','get','statefulset','postgres','--ignore-not-found','-o','json',capture=True)
    if existing.strip():
        pod=json.loads(existing)['spec']['template']['spec']
        claim=next(v for v in pod['volumes'] if v['name']=='data')['persistentVolumeClaim']['claimName']
        if claim!='postgres-data-ceph':
            raise RuntimeError('Existing PostgreSQL uses another PVC; run lab.ps1 pg-ceph to migrate safely')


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
    omitted = {'argocd-dex-server', 'argocd-applicationset-controller', 'argocd-notifications-controller'}
    resources = {
        'argocd-application-controller': ('100m', '256Mi', '1Gi'),
        'argocd-repo-server': ('50m', '128Mi', '512Mi'),
        'argocd-server': ('50m', '128Mi', '512Mi'),
        'argocd-redis': ('25m', '32Mi', '128Mi')}
    output = []
    for obj in objects:
        if not obj:
            continue
        kind, name = obj['kind'], obj['metadata']['name']
        if kind == 'Deployment' and name in omitted:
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
                           'admin.enabled': 'true', 'users.anonymous.enabled': 'false'}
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


def configure_keycloak(credentials):
    try:
        token = login('lab-admin', credentials['keycloak_admin_password'])
    except urllib.error.HTTPError as error:
        if error.code not in (400, 401):
            raise
        token = login('bootstrap-admin', credentials['keycloak_bootstrap_password'])
    master = '/auth/admin/realms/master'
    users = http(master + '/users?username=lab-admin&exact=true', token=token)
    if not users:
        http(master + '/users', 'POST', {'username': 'lab-admin', 'enabled': True,
             'email': 'lab-admin@interview.invalid', 'emailVerified': True,
             'firstName': 'Lab', 'lastName': 'Admin',
             'credentials': [{'type': 'password', 'value': credentials['keycloak_admin_password'],
                              'temporary': False}]}, token)
        users = http(master + '/users?username=lab-admin&exact=true', token=token)
        role = http(master + '/roles/admin', token=token)
        http(master + f'/users/{users[0]["id"]}/role-mappings/realm', 'POST', [role], token)
    token = login('lab-admin', credentials['keycloak_admin_password'])
    if CONFIG.get('keycloak_admin_url'):
        # Keep master-realm browser authentication on the private admin tunnel.
        master_realm=http(master,token=token)
        attributes=master_realm.get('attributes',{})
        attributes['frontendUrl']=CONFIG['keycloak_admin_url']+'/auth'
        http(master,'PUT',{'attributes':attributes},token)
        token=login('lab-admin',credentials['keycloak_admin_password'])
    realms = http('/auth/admin/realms', token=token)
    if not any(r['realm'] == REALM for r in realms):
        http('/auth/admin/realms', 'POST', {'realm': REALM, 'enabled': True, 'sslRequired': 'all',
             'registrationAllowed': False, 'resetPasswordAllowed': False}, token)
    prefix = f'/auth/admin/realms/{REALM}'
    groups = http(prefix + '/groups?search=argocd-admins&exact=true', token=token)
    if not groups:
        http(prefix + '/groups', 'POST', {'name': 'argocd-admins'}, token)
        groups = http(prefix + '/groups?search=argocd-admins&exact=true', token=token)
    client = {'clientId': 'argocd', 'name': 'Argo CD', 'protocol': 'openid-connect',
              'enabled': True, 'publicClient': False, 'standardFlowEnabled': True,
              'directAccessGrantsEnabled': False, 'implicitFlowEnabled': False,
              'serviceAccountsEnabled': False, 'secret': credentials['oidc_client_secret'],
              'redirectUris': [BASE + '/argocd/auth/callback'], 'webOrigins': [BASE],
              'attributes': {'post.logout.redirect.uris': BASE + '/argocd'},
              'defaultClientScopes': ['web-origins', 'acr', 'roles', 'profile', 'email'],
              'protocolMappers': [{'name': 'groups', 'protocol': 'openid-connect',
                 'protocolMapper': 'oidc-group-membership-mapper',
                 'config': {'claim.name': 'groups', 'full.path': 'false', 'id.token.claim': 'true',
                            'access.token.claim': 'true', 'userinfo.token.claim': 'true'}}]}
    clients = http(prefix + '/clients?clientId=argocd', token=token)
    if clients:
        http(prefix + '/clients/' + clients[0]['id'], 'PUT', client, token)
    else:
        http(prefix + '/clients', 'POST', client, token)
    # A named groups scope lets Argo CD explicitly request group claims.
    scopes = http(prefix + '/client-scopes', token=token)
    scope = next((s for s in scopes if s['name'] == 'groups'), None)
    if scope is None:
        http(prefix + '/client-scopes', 'POST', {'name': 'groups', 'protocol': 'openid-connect',
             'attributes': {'include.in.token.scope': 'true', 'display.on.consent.screen': 'false'}}, token)
        scope = next(s for s in http(prefix + '/client-scopes', token=token) if s['name'] == 'groups')
    client_id = http(prefix + '/clients?clientId=argocd', token=token)[0]['id']
    http(prefix + f'/clients/{client_id}/default-client-scopes/{scope["id"]}', 'PUT', token=token)
    users = http(prefix + '/users?username=operator&exact=true', token=token)
    if not users:
        http(prefix + '/users', 'POST', {'username': 'operator', 'enabled': True,
             'email': 'operator@interview.invalid', 'emailVerified': True,
             'firstName': 'Interview', 'lastName': 'Operator',
             'credentials': [{'type': 'password', 'value': credentials['operator_password'],
                              'temporary': False}]}, token)
        users = http(prefix + '/users?username=operator&exact=true', token=token)
    http(prefix + f'/users/{users[0]["id"]}/groups/{groups[0]["id"]}', 'PUT', token=token)
    for user in http(master + '/users?username=bootstrap-admin&exact=true', token=token):
        http(master + '/users/' + user['id'], 'DELETE', token=token)
    print('Keycloak realm, permanent administrator and Argo CD operator configured.', flush=True)


def main():
    command([str(PAYLOAD / '.venv/bin/python'), str(PAYLOAD / 'verify-lab.py'), '--stage', 'storage', '--wait', '60'])
    assert_postgres_storage()
    credentials = ensure_state()
    ensure_certificates()
    apply([{'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': name,
            'labels': {'lab.interview/web-exposed': 'true', 'app.kubernetes.io/managed-by': 'interview-lab'}}}
           for name in ['platform-gateway', 'keycloak', 'argocd']])
    apply(make_secret('platform-credentials', 'keycloak', {k: credentials[k] for k in [
        'postgres_admin_password', 'keycloak_db_password', 'keycloak_bootstrap_password']}))
    apply(make_secret('platform-tls', 'platform-gateway', {
        'tls.crt': (STATE / 'gateway.crt').read_text(), 'tls.key': (STATE / 'gateway.key').read_text()},
        secret_type='kubernetes.io/tls'))
    text = (ROOT / 'resources.yaml').read_text()
    for key, value in {'POSTGRES_IMAGE': CONFIG['postgres_image'], 'KEYCLOAK_IMAGE': CONFIG['keycloak_image'],
                       'BASE_URL': BASE, 'EDGE_IP': EDGE}.items():
        text = text.replace('__' + key + '__', value)
    objects = list(yaml.safe_load_all(text))
    if LAB.get('environment') == 'aws':
        for obj in objects:
            if obj['kind'] == 'Gateway':
                obj['spec']['listeners'][0]['port'] = CONFIG['gateway_port']
            if obj['kind'] == 'HTTPRoute' and obj['metadata']['name'] == 'keycloak':
                rule = obj['spec']['rules'][0]
                rule['matches'] = [{'path': {'type': 'PathPrefix', 'value': path}} for path in
                    [f'/auth/realms/{REALM}', '/auth/resources', '/auth/js']]
                values = {'X-Forwarded-Host': urllib.parse.urlsplit(BASE).netloc,
                          'X-Forwarded-Port': str(CONFIG['gateway_port'])}
                for header in rule['filters'][0]['requestHeaderModifier']['set']:
                    if header['name'] in values:
                        header['value'] = values[header['name']]
            if obj['kind'] == 'Deployment' and obj['metadata']['name'] == 'keycloak':
                env = obj['spec']['template']['spec']['containers'][0]['env']
                for item in env:
                    if item['name'] == 'KC_PROXY_TRUSTED_ADDRESSES':
                        item['value'] += ',127.0.0.1/32'
                env.append({'name': 'KC_HOSTNAME_ADMIN', 'value': CONFIG['keycloak_admin_url'] + '/auth'})
    migration = STATE / 'migration/keycloak.dump'
    restore = migration.exists() and not (STATE / 'migration/restored').exists()
    if restore:
        for obj in objects:
            if obj['kind'] == 'Deployment' and obj['metadata']['name'] == 'keycloak':
                obj['spec']['replicas'] = 0
    # Start storage and identity while Argo CD's image is downloaded on worker1.
    apply(objects)
    install_argocd(credentials)
    kubectl('-n', 'keycloak', 'rollout', 'status', 'statefulset/postgres', '--timeout=600s')
    if restore:
        result = subprocess.run([KUBECTL, '-n', 'keycloak', 'exec', '-i', 'postgres-0', '--',
            'pg_restore', '--clean', '--if-exists', '--no-owner', '--exit-on-error',
            '-U', 'keycloak', '-d', 'keycloak'], input=migration.read_bytes(), capture_output=True)
        private_write(STATE / 'migration/restore.log', result.stderr.decode(errors='replace'))
        if result.returncode:
            raise RuntimeError('PostgreSQL logical restore failed; inspect the private migration log')
        counts = kubectl('-n', 'keycloak', 'exec', 'postgres-0', '--', 'psql', '-U', 'postgres',
            '-d', 'keycloak', '-At', '-c',
            'SELECT (SELECT count(*) FROM realm),(SELECT count(*) FROM user_entity),(SELECT count(*) FROM client);',
            capture=True).strip()
        assert counts == (STATE / 'migration/source-counts.txt').read_text().strip(), \
            'Restored Keycloak realm/user/client counts differ from the source backup'
        print('PASS restored realm/user/client counts match the source backup: ' + counts, flush=True)
        private_write(STATE / 'migration/restored', dt.datetime.now(dt.timezone.utc).isoformat() + '\n')
        kubectl('-n', 'keycloak', 'scale', 'deployment/keycloak', '--replicas=1')
        print('PostgreSQL logical backup restored before starting Keycloak.', flush=True)
    kubectl('-n', 'keycloak', 'rollout', 'status', 'deployment/keycloak', '--timeout=900s')
    kubectl('-n', 'platform-gateway', 'wait', 'gateway/platform', '--for=condition=Programmed', '--timeout=180s')
    for attempt in range(30):
        try:
            http('/auth/realms/master/.well-known/openid-configuration')
            break
        except (urllib.error.URLError, TimeoutError):
            if attempt == 29:
                raise
            time.sleep(2)
    configure_keycloak(credentials)
    for kind, name in [('statefulset', 'argocd-application-controller'), ('deployment', 'argocd-redis'),
                       ('deployment', 'argocd-repo-server'), ('deployment', 'argocd-server')]:
        kubectl('-n', 'argocd', 'rollout', 'status', f'{kind}/{name}', '--timeout=600s')
    access = json.loads((STATE / 'web-access.json').read_text()) if (STATE / 'web-access.json').exists() else {}
    access.update({'argocd_url': BASE + '/argocd/', 'keycloak_admin_url': CONFIG.get('keycloak_admin_url', BASE) + '/auth/admin/master/console/',
              'argocd_local': {'username': 'admin', 'password': credentials['argocd_admin_password']},
              'keycloak_admin': {'username': 'lab-admin', 'password': credentials['keycloak_admin_password']},
              'argocd_keycloak_login': {'username': 'operator', 'password': credentials['operator_password']}})
    private_write(STATE / 'web-access.json', json.dumps(access, indent=2) + '\n')
    admin_base = CONFIG.get('keycloak_admin_url', BASE)
    print(f'Web platform ready: {BASE}/argocd/ and {admin_base}/auth/admin/master/console/', flush=True)
    print(f'Credentials stored privately in {STATE}/web-access.json', flush=True)


if __name__ == '__main__':
    main()
