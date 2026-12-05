# 역할: PC에서 TLS·관리 포트 공개 여부 검사
# 실행: WSL .venv/bin/python, 서비스 설치 후
# 입출력·영향: Terraform 출력 → HTTP·TCP 조회와 .local/aws/external-check.json; 서비스 변경 없음
"""Check public TLS, identity routing and management-port isolation from the PC."""
import argparse
import concurrent.futures
import hashlib
import json
import pathlib
import socket
import ssl
import time
import urllib.error
import urllib.request

root=pathlib.Path(__file__).resolve().parents[3]
lab=json.loads((root/'.local/aws/terraform-output.json').read_text())['lab']['value']
nodes=lab['nodes']
edge=nodes['worker1']['public_ip']
base='https://'+edge
context=ssl.create_default_context()
with socket.create_connection((edge,443),timeout=15) as connection:
    with context.wrap_socket(connection,server_hostname=edge) as tls:
        certificate=tls.getpeercert()
        fingerprint=hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
assert ssl.cert_time_to_seconds(certificate['notAfter'])>time.time()+86400
with urllib.request.urlopen(base+'/auth/realms/interview/.well-known/openid-configuration',context=context,timeout=20) as response:
    discovery=json.load(response)
assert discovery['issuer']==base+'/auth/realms/interview'
with urllib.request.urlopen(base+'/argocd/',context=context,timeout=20) as response:
    assert response.status==200 and '<html' in response.read().decode().lower()
denied={}
for path in ('/auth/admin/realms','/auth/realms/master/.well-known/openid-configuration','/ceph-dashboard/api/health/minimal'):
    try:
        with urllib.request.urlopen(base+path,context=context,timeout=20) as response:
            body=response.read()
            assert response.headers.get_content_type()=='text/html' and b'kc-form-login' in body, 'Management content exposed'
            denied[path]='login wall; no management route'
    except urllib.error.HTTPError as error:
        assert error.code in (401,403,404)
        denied[path]=error.code

targets=[(name,port) for name in ('cp1','worker1','worker2') for port in (22,6443,2379,10250,5432,7000,30000)]
def check(target):
    name,port=target
    try:
        with socket.create_connection((nodes[name]['public_ip'],port),timeout=3):
            return {'node':name,'port':port,'reachable':True}
    except OSError:
        return {'node':name,'port':port,'reachable':False}
with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
    ports=list(pool.map(check,targets))
assert not any(item['reachable'] for item in ports), 'A management port is publicly reachable'
report={'timestampUTC':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
        'publicURL':base,'certificateSerial':certificate['serialNumber'],
        'certificateExpires':certificate['notAfter'],'certificateSHA256':fingerprint,
        'managementHTTP':denied,'blockedTCPPorts':ports}
parser=argparse.ArgumentParser()
parser.add_argument('--output',default='.local/aws/external-check.json')
args=parser.parse_args()
target=(root/args.output).resolve()
assert target.is_relative_to(root/'.local/aws'), 'Evidence must remain in the private local folder'
target.write_text(json.dumps(report,indent=2)+'\n')
print('PASS public trusted TLS/IP SAN, OIDC discovery, Argo CD and management route isolation')
print('PASS 21 management-port connection checks from the PC: none reachable')
print('Certificate expires: '+certificate['notAfter']+'; serial: '+certificate['serialNumber'])
