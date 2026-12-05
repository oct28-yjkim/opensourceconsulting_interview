# 역할: 로그인 realm·클라이언트·사용자 설정
# 실행: Argo CD platform의 Sync Job
# 입출력·영향: credentials·환경값 → Keycloak API 변경; AWS 관리 realm은 터널 주소 사용
"""Keycloak이 준비된 후 realm·클라이언트·그룹을 멱등하게 설정한다. 비밀번호는 로그에 쓰지 않는다."""
import json
import os
import pathlib
import ssl
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ['BASE_URL']
REALM = os.environ.get('REALM', 'interview')
ADMIN_BASE = os.environ.get('ADMIN_BASE_URL') or BASE
ADMIN_FRONTEND = os.environ.get('ADMIN_FRONTEND_URL')
CONTEXT = ssl.create_default_context(cafile='/credentials/ca.crt')

def http(path, method='GET', body=None, token=None, form=False):
    headers = {}
    if ADMIN_BASE != BASE:
        parsed=urllib.parse.urlsplit(BASE)
        headers.update({'X-Forwarded-Proto':'https','X-Forwarded-Host':parsed.netloc,
                        'X-Forwarded-Port':str(parsed.port or 443)})
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
        data = (urllib.parse.urlencode(body) if form else json.dumps(body)).encode()
    request = urllib.request.Request(ADMIN_BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, context=CONTEXT, timeout=30) as response:
        raw = response.read()
        return json.loads(raw) if raw else None

def login(username, password):
    return http('/auth/realms/master/protocol/openid-connect/token', 'POST',
                {'grant_type':'password','client_id':'admin-cli','username':username,'password':password}, form=True)['access_token']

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
    if ADMIN_FRONTEND:
        master_realm=http(master,token=token)
        attributes=master_realm.get('attributes',{})
        attributes['frontendUrl']=ADMIN_FRONTEND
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

def identity(data):
    admin = data
    token = login('lab-admin', admin['keycloak_admin_password'])
    prefix = f'/auth/admin/realms/{REALM}'
    groups = http(prefix+'/groups?search=resume-viewers&exact=true', token=token)
    if not groups:
        http(prefix+'/groups','POST',{'name':'resume-viewers'},token)
        groups = http(prefix+'/groups?search=resume-viewers&exact=true',token=token)
    client = {'clientId':'resume-web','name':'Resume website','protocol':'openid-connect',
              'enabled':True,'publicClient':False,'standardFlowEnabled':True,
              'directAccessGrantsEnabled':False,'implicitFlowEnabled':False,'serviceAccountsEnabled':False,
              'secret':data['client_secret'],'redirectUris':[BASE+'/oauth2/callback'], 'webOrigins':[BASE],
              'attributes':{'pkce.code.challenge.method':'S256'},
              'defaultClientScopes':['profile','email','roles','groups'],
              'protocolMappers':[
                {'name':'groups','protocol':'openid-connect','protocolMapper':'oidc-group-membership-mapper',
                 'config':{'claim.name':'groups','full.path':'false','id.token.claim':'true',
                           'access.token.claim':'true','userinfo.token.claim':'true'}},
                {'name':'resume-audience','protocol':'openid-connect','protocolMapper':'oidc-audience-mapper',
                 'config':{'included.client.audience':'resume-web','id.token.claim':'true','access.token.claim':'true'}}]}
    clients = http(prefix+'/clients?clientId=resume-web',token=token)
    if clients:
        http(prefix+'/clients/'+clients[0]['id'],'PUT',client,token)
    else:
        http(prefix+'/clients','POST',client,token)
    users = http(prefix+'/users?username=viewer&exact=true',token=token)
    if not users:
        http(prefix+'/users','POST',{'username':'viewer','enabled':True,'email':'viewer@interview.invalid',
              'emailVerified':True,'firstName':'Resume','lastName':'Viewer',
              'credentials':[{'type':'password','value':data['viewer_password'],'temporary':False}]},token)
        users=http(prefix+'/users?username=viewer&exact=true',token=token)
    for name in ['viewer','operator']:
        user=http(prefix+f'/users?username={name}&exact=true',token=token)[0]
        http(prefix+f'/users/{user["id"]}/groups/{groups[0]["id"]}','PUT',token=token)
    print('Resume OIDC client and viewer group configured.', flush=True)

if __name__ == '__main__':
    credentials = json.loads(pathlib.Path('/credentials/credentials.json').read_text())
    configure_keycloak(credentials)
    identity(credentials)
