# 역할: Keycloak 관리 화면 로그인 검사
# 실행: Bastion의 기본 모드
# 입출력·영향: 로컬 터널·관리자 state → PKCE 로그인 검사; --configure는 제거된 함수를 참조하므로 사용하지 않음
"""Inspect the browser-visible admin console endpoints without logging credentials."""
import json
import argparse
import base64
import hashlib
import http.cookiejar
import pathlib
import re
import secrets
import sys
import urllib.request
import urllib.parse
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'resume'))
from common import p
from verify import LoginForm
parser=argparse.ArgumentParser()
parser.add_argument('--configure',action='store_true')
if parser.parse_args().configure:
    p.configure_keycloak(json.loads((p.STATE/'secrets.json').read_text()))
p.ensure_port_forward('keycloak','svc/keycloak',18081,8080)
with urllib.request.urlopen('http://127.0.0.1:18081/auth/admin/master/console/',timeout=20) as response:
    page=response.read().decode()
match=re.search(r'<script id="environment" type="application/json">(.*?)</script>',page,re.S)
assert match, 'Admin console environment not found'
environment=json.loads(match.group(1))
assert environment['authServerUrl']==p.CONFIG['keycloak_admin_url']+'/auth'
assert environment['authUrl']==p.CONFIG['keycloak_admin_url']+'/auth'
private=p.CONFIG['keycloak_admin_url']
callback=private+'/auth/admin/master/console/'
verifier=secrets.token_urlsafe(48)
challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
query=urllib.parse.urlencode({'client_id':'security-admin-console','response_type':'code',
    'scope':'openid','redirect_uri':callback,'state':secrets.token_hex(12),
    'code_challenge':challenge,'code_challenge_method':'S256'})
class LoopbackCookiePolicy(http.cookiejar.DefaultCookiePolicy):
    def return_ok_secure(self,cookie,request):
        # Chromium treats loopback as trustworthy. Python's cookiejar does not.
        # Mirror only this exact private tunnel; public HTTPS policy is unchanged.
        if request.host=='127.0.0.1:18081' and cookie.domain=='127.0.0.1':
            return True
        return super().return_ok_secure(cookie,request)

jar=http.cookiejar.CookieJar(policy=LoopbackCookiePolicy())
browser=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
with browser.open(private+'/auth/realms/master/protocol/openid-connect/auth?'+query,timeout=20) as response:
    form=LoginForm()
    form.feed(response.read().decode())
    page_url=response.url
assert form.action, 'Expected private admin login form'
action=urllib.parse.urljoin(page_url,form.action)
assert urllib.parse.urlsplit(action).netloc=='127.0.0.1:18081'
credentials=json.loads((p.STATE/'secrets.json').read_text())
form.fields.update({'username':'lab-admin','password':credentials['keycloak_admin_password']})
with browser.open(urllib.request.Request(action,data=urllib.parse.urlencode(form.fields).encode()),timeout=20) as response:
    response.read()
    code=urllib.parse.parse_qs(urllib.parse.urlsplit(response.url).query)['code'][0]
token_request=urllib.request.Request(private+'/auth/realms/master/protocol/openid-connect/token',
    data=urllib.parse.urlencode({'grant_type':'authorization_code','client_id':'security-admin-console',
        'redirect_uri':callback,'code':code,'code_verifier':verifier}).encode())
with browser.open(token_request,timeout=20) as response:
    token=json.load(response)['access_token']
assert any(realm['realm']=='interview' for realm in p.http('/auth/admin/realms',token=token))
print('PASS private admin console endpoints, PKCE login, callback and authorized realm API',flush=True)
