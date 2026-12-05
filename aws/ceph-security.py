# 역할: 초기 Ceph AES256K 전환 보조
# 실행: Bastion의 예외 작업; 일반 설치 순서에 없음
# 입출력·영향: 커널·CSI·기존 PVC·키 검사 → CephCluster 인증 설정 변경; 기존 데이터 환경에서 임의 실행 금지
"""Use AES256K on the fresh AWS cluster after validating kernel and CSI support."""
import json
import pathlib
import re
import sys
import time

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'resume'))
from common import p, ssh

assert p.LAB.get('environment')=='aws'
for node in ('cp1','worker1','worker2'):
    version=p.command(ssh(node)+['uname -r'],capture=True).strip()
    match=re.match(r'(\d+)\.(\d+)',version)
    assert match and tuple(map(int,match.groups())) >= (7,0), 'AES256K requires Linux 7.0+'
    fips=p.command(ssh(node)+['cat /proc/sys/crypto/fips_enabled 2>/dev/null || true'],capture=True).strip()
    assert fips in ('','0'), 'FIPS requires separate Linux 7.2+ validation'
driver=json.loads(p.kubectl('-n','rook-ceph','get','deployment','rook-ceph.rbd.csi.ceph.com-ctrlplugin','-o','json',capture=True))
image=driver['spec']['template']['spec']['containers'][0]['image']
match=re.search(r'cephcsi:v(\d+)\.(\d+)\.(\d+)',image)
assert match and tuple(map(int,match.groups())) >= (3,17,1), 'CSI must support AES256K'

def ceph(*args):
    return p.kubectl('-n','rook-ceph','exec','deployment/rook-ceph-operator','--','ceph',
        '--conf=/var/lib/rook/rook-ceph/rook-ceph.config',
        '--keyring=/var/lib/rook/rook-ceph/client.admin.keyring',*args,capture=True)

cluster=json.loads(p.kubectl('-n','rook-ceph','get','cephcluster','rook-ceph','-o','json',capture=True))
if cluster.get('status',{}).get('cephx',{}).get('csi',{}).get('keyType') != 'aes256k':
    # No old application mounts exist during initial AWS installation.
    assert not json.loads(p.kubectl('get','pvc','-A','-o','json',capture=True))['items'], 'Existing PVCs require a staged rotation'
    generation=cluster['status']['cephx']['csi'].get('keyGeneration',1)+1
    p.kubectl('-n','rook-ceph','patch','cephcluster','rook-ceph','--type=merge','--patch-file=/dev/stdin',
        data=json.dumps({'spec':{'security':{'cephx':{'csi':{'keyType':'aes256k',
            'keyRotationPolicy':'KeyGeneration','keyGeneration':generation,'keepPriorKeyCountMax':0}}}}}))
deadline=time.monotonic()+300
while True:
    health=json.loads(ceph('health','detail','--format=json'))
    if not set(health.get('checks',{})) & {'AUTH_INSECURE_CLIENT_KEY_TYPE','AUTH_INSECURE_SERVICE_KEY_TYPE','AUTH_INSECURE_SERVICE_TICKETS'}:
        break
    assert time.monotonic()<deadline, 'Ceph key migration did not complete'
    time.sleep(5)
# Do not emit raw key metadata or key material into logs.
keys=json.loads(ceph('auth','dump-keys','--format=json'))
def key_types(obj):
    if isinstance(obj,dict):
        for key,value in obj.items():
            if key in ('key_type','keyType','type_str') and value in ('aes','aes256k'):
                yield value
            yield from key_types(value)
    elif isinstance(obj,list):
        for value in obj:
            yield from key_types(value)
types=set(key_types(keys))
assert types=={'aes256k'}, 'All Ceph key types must be verified before restricting ciphers'
p.kubectl('-n','rook-ceph','patch','cephcluster','rook-ceph','--type=merge','--patch-file=/dev/stdin',
    data=json.dumps({'spec':{'security':{'cephx':{'allowedCiphers':['aes256k']}}}}))
print('PASS all Ceph keys use AES256K; restricted allowed ciphers after kernel/CSI validation.',flush=True)
