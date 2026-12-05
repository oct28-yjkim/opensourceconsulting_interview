"""Prometheus를 설치하고 Ceph Dashboard의 조회 주소를 연결한다."""
import base64
import hashlib
import json
import ssl
import urllib.request

import yaml
from common import ROOT, p

PROMETHEUS_URL='http://interview-prometheus.rook-ceph.svc.cluster.local:9090'


# Ceph Dashboard API를 호출한다. 인증서 검증에는 이 실습의 CA를 사용한다.
def api(path,token=None,method='GET',body=None):
    headers={'Accept':'application/vnd.ceph.api.v1.0+json'}
    if token:
        headers['Authorization']='Bearer '+token
    if body is not None:
        headers['Content-Type']='application/json'
    req=urllib.request.Request(p.BASE+'/ceph-dashboard'+path,method=method,headers=headers,
        data=json.dumps(body).encode() if body is not None else None)
    context=ssl.create_default_context(cafile=str(p.STATE/'ca.crt'))
    with urllib.request.urlopen(req,context=context,timeout=30) as response:
        raw=response.read()
        return json.loads(raw) if raw else None


# Kubernetes Secret에서 Ceph 관리자 비밀번호를 읽고 API 토큰을 받는다.
def login():
    secret=json.loads(p.kubectl('-n','rook-ceph','get','secret','rook-ceph-dashboard-password','-o','json',capture=True))
    password=base64.b64decode(secret['data']['password']).decode()
    return api('/api/auth',method='POST',body={'username':'admin','password':password})['token']


# Prometheus YAML 적용 → 준비 대기 → 설정 검사 → Dashboard의 조회 URL 저장.
def install():
    cluster=json.loads(p.kubectl('-n','rook-ceph','get','cephcluster','rook-ceph','-o','json',capture=True))
    assert cluster['status']['phase']=='Ready', 'Ceph must be Ready before monitoring installation'
    fsid=cluster['status']['ceph']['fsid']
    objects=list(yaml.safe_load_all((ROOT/'monitoring.yaml').read_text().replace('__CEPH_FSID__',fsid)))
    config=next(o for o in objects if o['kind']=='ConfigMap')
    deployment=next(o for o in objects if o['kind']=='Deployment')
    deployment['spec']['template']['metadata']['annotations']={
        'lab.interview/config-sha256':hashlib.sha256(config['data']['prometheus.yml'].encode()).hexdigest()}
    p.apply(objects)
    p.kubectl('-n','rook-ceph','rollout','status','deployment/interview-prometheus','--timeout=300s')
    p.kubectl('-n','rook-ceph','exec','deployment/interview-prometheus','--',
              '/bin/promtool','check','config','/etc/prometheus/prometheus.yml')
    token=login()
    api('/api/settings/prometheus_api_host',token,'PUT',{'value':PROMETHEUS_URL})
    print('Ceph Dashboard connected to the internal Prometheus Service.',flush=True)


if __name__=='__main__':
    install()
