# 역할: 플랫폼 로그인·OIDC·권한 검사
# 실행: verify-lab --deep → Bastion
# 입출력·영향: 계정 state·HTTPS → 로그인·관리 API·Argo CD 권한 확인; 설치 없음
"""Exercise HTTPS, local login, Keycloak admin API and the OIDC redirect flow."""
import http.cookiejar
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import install


def wait_for_response(request):
    # Pod readiness can precede Envoy endpoint propagation or DB reconnection.
    deadline = time.monotonic() + 60
    while True:
        try:
            return request()
        except urllib.error.HTTPError as error:
            if error.code not in (500, 502, 503, 504) or time.monotonic() >= deadline:
                raise
            time.sleep(2)


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.action = None
        self.fields = {}
        self.active = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form' and attrs.get('id') == 'kc-form-login':
            self.action = attrs.get('action')
            self.active = True
        if self.active and tag == 'input' and attrs.get('name') and attrs.get('type') == 'hidden':
            self.fields[attrs['name']] = attrs.get('value', '')

    def handle_endtag(self, tag):
        if tag == 'form':
            self.active = False


def verify_postgres_storage():
    def resource(kind, name, namespace=True):
        args = ['-n', 'keycloak'] if namespace else []
        return json.loads(install.kubectl(*args, 'get', kind, name, '-o', 'json', capture=True))

    for obj in [resource('statefulset', 'postgres'), resource('pod', 'postgres-0')]:
        spec = obj['spec']['template']['spec'] if 'template' in obj['spec'] else obj['spec']
        volume = next(v for v in spec['volumes'] if v['name'] == 'data')
        assert volume['persistentVolumeClaim']['claimName'] == 'postgres-data-ceph'
    pvc = resource('pvc', 'postgres-data-ceph')
    assert pvc['status']['phase'] == 'Bound'
    assert pvc['spec']['storageClassName'] == 'rook-resume-rbd'
    assert pvc['status']['capacity']['storage'] == '4Gi'
    pv = resource('pv', pvc['spec']['volumeName'], namespace=False)
    assert pv['spec']['csi']['driver'] == 'rook-ceph.rbd.csi.ceph.com'
    assert pv['spec']['persistentVolumeReclaimPolicy'] == 'Retain'
    print('PASS PostgreSQL Pod -> Ceph RBD PVC (4Gi, Retain)', flush=True)


def main():
    verify_postgres_storage()
    credentials = json.loads((install.STATE / 'secrets.json').read_text())
    ca = ssl.create_default_context(cafile=str(install.STATE / 'ca.crt'))
    paths=['/argocd/'] if install.LAB.get('environment')=='aws' else ['/argocd/', '/auth/admin/master/console/']
    for path in paths:
        with wait_for_response(lambda: urllib.request.urlopen(
                install.BASE + path, context=ca, timeout=30)) as response:
            assert response.status == 200 and '<html' in response.read().decode().lower()
        print(f'PASS HTTPS UI: {path}', flush=True)
    discovery = install.http(f'/auth/realms/{install.REALM}/.well-known/openid-configuration')
    assert discovery['issuer'] == f'{install.BASE}/auth/realms/{install.REALM}'
    admin_token = wait_for_response(lambda: install.login('lab-admin', credentials['keycloak_admin_password']))
    realm = install.http(f'/auth/admin/realms/{install.REALM}', token=admin_token)
    assert realm['realm'] == install.REALM
    print('PASS Keycloak permanent administrator and persistent realm', flush=True)
    session = install.http('/argocd/api/v1/session', 'POST',
                           {'username': 'admin', 'password': credentials['argocd_admin_password']})
    user = install.http('/argocd/api/v1/session/userinfo', token=session['token'])
    assert user['loggedIn'] is True
    print('PASS Argo CD local administrator login', flush=True)
    try:
        install.http('/argocd/api/v1/applications')
    except urllib.error.HTTPError as error:
        assert error.code in (401, 403)
    else:
        raise AssertionError('Anonymous access to applications was unexpectedly allowed')
    print('PASS anonymous access denied', flush=True)
    jar = http.cookiejar.CookieJar()
    browser = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ca),
                                          urllib.request.HTTPCookieProcessor(jar))
    browser.addheaders = [('User-Agent', 'InterviewLab-CLI-Verification/1.0')]
    login_url = install.BASE + '/argocd/auth/login?' + urllib.parse.urlencode(
        {'return_url': install.BASE + '/argocd/'})
    with browser.open(login_url, timeout=30) as response:
        page = response.read().decode()
        page_url = response.url
    form = LoginForm()
    form.feed(page)
    assert form.action, 'Expected the Keycloak login form after Argo CD redirect'
    form.fields.update({'username': 'operator', 'password': credentials['operator_password']})
    action = urllib.parse.urljoin(page_url, form.action)
    assert urllib.parse.urlsplit(action).netloc == urllib.parse.urlsplit(install.BASE).netloc
    with browser.open(urllib.request.Request(action,
                      data=urllib.parse.urlencode(form.fields).encode()), timeout=30) as response:
        response.read()
        assert response.url.startswith(install.BASE + '/argocd'), 'OIDC did not return to Argo CD'
    with browser.open(install.BASE + '/argocd/api/v1/session/userinfo', timeout=30) as response:
        sso_user = json.load(response)
    assert sso_user['loggedIn'] is True and 'argocd-admins' in sso_user.get('groups', [])
    with browser.open(install.BASE + '/argocd/api/v1/applications', timeout=30) as response:
        assert response.status == 200
        visible_apps = json.load(response)
    expected_apps = json.loads(install.kubectl('-n', 'argocd', 'get', 'applications', '-o', 'json', capture=True))
    expected_names = {app['metadata']['name'] for app in expected_apps.get('items', [])}
    assert expected_names == {'lab', 'platform', 'resume'}
    visible_names = {app['metadata']['name'] for app in visible_apps.get('items') or []}
    assert expected_names == visible_names, f'operator app list mismatch: expected {sorted(expected_names)}, got {sorted(visible_names)}'
    print('PASS Argo CD -> Keycloak operator login -> OIDC callback -> visible applications: '
          + ', '.join(sorted(visible_names)), flush=True)
    for app, prefix in [('platform', 'keycloak-'), ('resume', 'resume-web-')]:
        with browser.open(install.BASE + '/argocd/api/v1/applications/' + app
                          + '/resource-tree?appNamespace=argocd', timeout=30) as response:
            nodes = json.load(response).get('nodes', [])
        assert any(node['kind'] == 'ReplicaSet' for node in nodes), app + ': ReplicaSets hidden by project'
        pod = next((node for node in nodes if node['kind'] == 'Pod' and node['name'].startswith(prefix)), None)
        assert pod, app + ': workload Pods hidden by project'
        live = json.loads(install.kubectl('-n', pod['namespace'], 'get', 'pod', pod['name'], '-o', 'json', capture=True))
        query = urllib.parse.urlencode({'namespace': pod['namespace'],
            'container': live['spec']['containers'][0]['name'], 'follow': 'false', 'tailLines': 1, 'appNamespace': 'argocd'})
        with browser.open(install.BASE + '/argocd/api/v1/applications/' + app + '/pods/' + pod['name']
                          + '/logs?' + query, timeout=30) as response:
            entries = [json.loads(line) for line in response.read(65536).decode().splitlines() if line.strip()]
        assert not any('error' in entry for entry in entries), app + ': Pod log stream error'
        assert any(entry.get('result', {}).get('content') for entry in entries), app + ': Pod logs empty'
        print('PASS operator Pod tree and log stream: ' + app + ' (log contents not printed)', flush=True)
    with browser.open(install.BASE + '/argocd/auth/logout', timeout=30) as response:
        response.read()
        assert response.url.startswith(install.BASE + '/argocd'), 'Logout did not return to Argo CD'
    with browser.open(login_url, timeout=30) as response:
        assert 'kc-form-login' in response.read().decode(), 'Keycloak SSO remained active after Argo CD logout'
    print('PASS Argo CD logout ends Keycloak SSO and permits account switching', flush=True)


if __name__ == '__main__':
    main()
