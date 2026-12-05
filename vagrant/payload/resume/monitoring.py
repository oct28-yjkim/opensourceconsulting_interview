"""Install minimal Prometheus and validate the actual Ceph Dashboard graph APIs."""
import argparse
import base64
import hashlib
import json
import math
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

import yaml
from common import ROOT, p

PROMETHEUS_URL='http://interview-prometheus.rook-ceph.svc.cluster.local:9090'
# Ceph v20.2.4 dashboard-promqls.enum.ts, UtilizationCardQueries / CapacityCardQueries.
GRAPH_QUERIES={
    'used capacity':'ceph_cluster_total_used_bytes',
    'write IOPS':'sum(rate(ceph_pool_wr[1m]))',
    'read IOPS':'sum(rate(ceph_pool_rd[1m]))',
    'read latency':'avg_over_time(ceph_osd_apply_latency_ms[1m])',
    'write latency':'avg_over_time(ceph_osd_commit_latency_ms[1m])',
    'read throughput':'sum(rate(ceph_pool_rd_bytes[1m]))',
    'write throughput':'sum(rate(ceph_pool_wr_bytes[1m]))',
    'recovery throughput':'sum(rate(ceph_osd_recovery_bytes[1m]))',
    'nearfull threshold':'ceph_osd_nearfull_ratio',
    'full threshold':'ceph_osd_full_ratio',
}


def api(path,token=None,method='GET',body=None):
    headers={'Accept':'application/vnd.ceph.api.v1.0+json'}
    if token:
        headers['Authorization']='Bearer '+token
    if body is not None:
        headers['Content-Type']='application/json'
    if p.CONFIG.get('ceph_dashboard_url'):
        p.ensure_port_forward('rook-ceph','svc/rook-ceph-mgr-dashboard',17000,7000)
    req=urllib.request.Request(p.CONFIG.get('ceph_dashboard_url',p.BASE+'/ceph-dashboard')+path,method=method,headers=headers,
        data=json.dumps(body).encode() if body is not None else None)
    context=ssl.create_default_context(cafile=str(p.STATE/'ca.crt'))
    with urllib.request.urlopen(req,context=context,timeout=30) as response:
        raw=response.read()
        return json.loads(raw) if raw else None


def login():
    secret=json.loads(p.kubectl('-n','rook-ceph','get','secret','rook-ceph-dashboard-password','-o','json',capture=True))
    password=base64.b64decode(secret['data']['password']).decode()
    return api('/api/auth',method='POST',body={'username':'admin','password':password})['token']


def range_query(token,expression,start=None,end=None):
    end=int(time.time()) if end is None else end
    # Match the frontend's encodeURIComponent followed by its query serialization.
    params={'params':urllib.parse.quote(expression,safe="~()*!.'"),
            'start':end-300 if start is None else start,'end':end,'step':15}
    return api('/api/prometheus/data?'+urllib.parse.urlencode(params),token)


def verify(token=None):
    token=login() if token is None else token
    cluster=json.loads(p.kubectl('-n','rook-ceph','get','cephcluster','rook-ceph','-o','json',capture=True))
    assert cluster['spec']['dashboard'].get('prometheusEndpoint')==PROMETHEUS_URL, 'Set the Rook-managed dashboard endpoint'
    assert api('/api/settings/prometheus_api_host',token)['value']==PROMETHEUS_URL
    pending=[]
    deadline=time.monotonic()+180
    while time.monotonic()<deadline:
        pending=[]
        now=int(time.time())
        up=range_query(token,'up')
        jobs={series['metric']['job']:series['values'][-1]
              for series in up.get('result',[]) if series.get('values')}
        for job in ['ceph-mgr','ceph-exporter','prometheus']:
            if job not in jobs or jobs[job][1]!='1' or now-jobs[job][0]>45:
                pending.append('target '+job)
        for name,expression in GRAPH_QUERIES.items():
            result=range_query(token,expression)
            values=[v for series in result.get('result',[]) for v in series.get('values',[])]
            if not any(now-v[0]<=45 and math.isfinite(float(v[1])) for v in values):
                pending.append(name)
        if not pending:
            print('PASS all 3 Prometheus scrape targets UP',flush=True)
            print('PASS Ceph Dashboard: 8 utilization graphs and 2 capacity thresholds return current data',flush=True)
            return
        print('Waiting for samples: '+', '.join(pending),flush=True)
        time.sleep(15)
    raise RuntimeError('Missing dashboard samples: '+', '.join(pending))


def install():
    from common import verify_stage
    verify_stage('storage')
    verify_stage('platform')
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
    # Rook owns this setting and resets direct Dashboard API changes on reconcile.
    p.kubectl('-n','rook-ceph','patch','cephcluster','rook-ceph','--type=merge','--patch-file=/dev/stdin',
        data=json.dumps({'spec':{'dashboard':{'prometheusEndpoint':PROMETHEUS_URL,
                                            'prometheusEndpointSSLVerify':True}}}))
    deadline=time.monotonic()+180
    while True:
        try:
            # Rook may invalidate Dashboard sessions while reconciling settings.
            token=login()
            if api('/api/settings/prometheus_api_host',token)['value']==PROMETHEUS_URL:
                break
        except urllib.error.HTTPError as exc:
            if exc.code not in (401,502,503):
                raise
        except urllib.error.URLError:
            pass
        if time.monotonic()>=deadline:
            raise RuntimeError('Rook did not apply the declared Prometheus endpoint')
        time.sleep(5)
    print('Ceph Dashboard connected to the internal Prometheus Service.',flush=True)
    verify(token)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--verify-only',action='store_true')
    args=parser.parse_args()
    verify() if args.verify_only else install()
