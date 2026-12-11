# 역할: 단계별 상태·기능 검사 진입점
# 실행: lab.sh {vagrant|aws} check 또는 bootstrap → Bastion
# 입출력·영향: --stage·--deep·--wait → 상태·기능 검사; deep은 임시 Job 생성, 서비스 재설치·재시작 없음
"""Query lab readiness; --deep additionally exercises HTTPS/OIDC and permissions."""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
LAB = json.loads((ROOT / 'lab.json').read_text()) if (ROOT / 'lab.json').exists() else {}
KUBECTL = str(pathlib.Path.home() / '.local/bin/kubectl')
STAGES = ('cluster', 'storage', 'platform', 'resume', 'monitoring')
EXPECTED_CEPH_WARNINGS = {
    'POOL_NO_REDUNDANCY', 'AUTH_INSECURE_CLIENT_KEY_TYPE',
    'AUTH_INSECURE_KEYS_ALLOWED', 'AUTH_INSECURE_KEYS_CREATABLE',
}
if LAB.get('environment') == 'aws':
    EXPECTED_CEPH_WARNINGS = set(LAB.get('expected_ceph_warnings', ['POOL_NO_REDUNDANCY']))


class CheckFailed(RuntimeError):
    pass


def require(value, message):
    if not value:
        raise CheckFailed(message)


def get(kind, name=None, namespace=None):
    args = [KUBECTL, '--request-timeout=20s']
    if namespace:
        args += ['-n', namespace]
    args += ['get', kind]
    if name:
        args.append(name)
    result = subprocess.run(args + ['-o', 'json'], capture_output=True, text=True, timeout=30)
    require(result.returncode == 0, result.stderr.strip() or f'Cannot read {kind}/{name}')
    return json.loads(result.stdout)


def conditions_ready(obj, conditions, required):
    generation = obj.get('metadata', {}).get('generation', 0)
    return all(any(c.get('type') == kind and c.get('status') == 'True'
                   and c.get('observedGeneration', generation) >= generation
                   for c in conditions) for kind in required)


def workload(namespace, kind, name):
    obj = get(kind, name, namespace)
    status, spec = obj.get('status', {}), obj['spec']
    require(status.get('observedGeneration', 0) >= obj['metadata'].get('generation', 0),
            f'{namespace}/{name}: controller has not observed the current configuration')
    if kind == 'daemonset':
        desired = status.get('desiredNumberScheduled', 0)
        require(desired > 0 and status.get('numberReady', 0) == desired
                and status.get('updatedNumberScheduled', 0) == desired,
                f'{namespace}/{name}: DaemonSet is not ready')
    else:
        desired = spec.get('replicas', 1)
        require(desired > 0 and status.get('readyReplicas', 0) == desired
                and status.get('updatedReplicas', 0) == desired,
                f'{namespace}/{name}: replicas are not ready')
    return obj


def pvc(namespace, name, size):
    obj = get('pvc', name, namespace)
    require(obj.get('status', {}).get('phase') == 'Bound', f'{namespace}/{name}: PVC is not Bound')
    require(obj['spec'].get('storageClassName') == 'rook-resume-rbd', f'{name}: wrong StorageClass')
    require(obj['status'].get('capacity', {}).get('storage') == size, f'{name}: unexpected capacity')
    volume = get('pv', obj['spec']['volumeName'])
    require(volume['spec'].get('csi', {}).get('driver') == 'rook-ceph.rbd.csi.ceph.com',
            f'{name}: volume is not Ceph RBD')
    require(volume['spec'].get('persistentVolumeReclaimPolicy') == 'Retain', f'{name}: expected Retain')


def route(namespace, name):
    obj = get('httproute', name, namespace)
    parents = obj.get('status', {}).get('parents', [])
    require(any(p.get('parentRef', {}).get('name') == 'platform'
                and p.get('parentRef', {}).get('namespace', namespace) == 'platform-gateway'
                and conditions_ready(obj, p.get('conditions', []), ('Accepted', 'ResolvedRefs'))
                for p in parents), f'{namespace}/{name}: HTTPRoute is not accepted/resolved')


def cluster():
    nodes = get('nodes')['items']
    require({n['metadata']['name'] for n in nodes} == {'cp1', 'worker1', 'worker2'}, 'Expected three lab nodes')
    for node in nodes:
        conditions = node.get('status', {}).get('conditions', [])
        require(conditions_ready(node, conditions, ('Ready',)), f'{node["metadata"]["name"]}: not Ready')
        require(not any(c['type'] in ('MemoryPressure', 'DiskPressure', 'PIDPressure') and c['status'] == 'True'
                        for c in conditions), f'{node["metadata"]["name"]}: resource pressure')
    for name in ('cilium', 'cilium-envoy'):
        workload('kube-system', 'daemonset', name)
    for name in ('coredns', 'cilium-operator'):
        workload('kube-system', 'deployment', name)


def storage():
    obj = get('cephcluster', 'rook-ceph', 'rook-ceph')
    status = obj.get('status', {})
    require(status.get('phase') == 'Ready', 'Ceph cluster is not Ready')
    health = status.get('ceph', {}).get('health')
    details = set(status.get('ceph', {}).get('details', {}))
    require(health in ('HEALTH_OK', 'HEALTH_WARN'), f'Ceph health: {health}')
    if health == 'HEALTH_WARN':
        require(details and not details - EXPECTED_CEPH_WARNINGS,
                'Investigate Ceph warnings: ' + ', '.join(sorted(details)))
        print('WARN Ceph lab limitations: ' + ', '.join(sorted(details)), flush=True)
    require(get('cephblockpool', 'resume-pool', 'rook-ceph').get('status', {}).get('phase') == 'Ready',
            'Ceph pool is not Ready')
    sc = get('storageclass', 'rook-resume-rbd')
    require(sc.get('provisioner') == 'rook-ceph.rbd.csi.ceph.com' and sc.get('reclaimPolicy') == 'Retain',
            'Unexpected Ceph StorageClass')
    for name in ('rook-ceph-operator', 'ceph-csi-controller-manager', 'rook-ceph.rbd.csi.ceph.com-ctrlplugin'):
        workload('rook-ceph', 'deployment', name)
    deployments = get('deployments', namespace='rook-ceph')['items']
    for app in ('rook-ceph-mon', 'rook-ceph-mgr', 'rook-ceph-osd'):
        active = [d for d in deployments if d['metadata'].get('labels', {}).get('app') == app
                  and d.get('spec', {}).get('replicas', 1) > 0]
        require(active, f'No active {app} deployment')
        for deployment in active:
            workload('rook-ceph', 'deployment', deployment['metadata']['name'])
    workload('rook-ceph', 'daemonset', 'rook-ceph.rbd.csi.ceph.com-nodeplugin')


def platform():
    sts = workload('keycloak', 'statefulset', 'postgres')
    pod = get('pod', 'postgres-0', 'keycloak')
    for spec in (sts['spec']['template']['spec'], pod['spec']):
        data = next((v for v in spec['volumes'] if v['name'] == 'data'), {})
        require(data.get('persistentVolumeClaim', {}).get('claimName') == 'postgres-data-ceph',
                'PostgreSQL is not using the Ceph PVC')
    pvc('keycloak', 'postgres-data-ceph', '4Gi')
    workload('keycloak', 'deployment', 'keycloak')
    workload('argocd', 'statefulset', 'argocd-application-controller')
    for name in ('argocd-server', 'argocd-repo-server', 'argocd-redis'):
        workload('argocd', 'deployment', name)
    gateway = get('gateway', 'platform', 'platform-gateway')
    require(conditions_ready(gateway, gateway.get('status', {}).get('conditions', []), ('Accepted', 'Programmed')),
            'HTTPS Gateway is not programmed')
    if LAB.get('service_network'):
        vip = LAB['service_network']['vip']
        service = get('service', 'cilium-gateway-platform', 'platform-gateway')
        require(service['spec']['type'] == 'LoadBalancer', 'Gateway must use a LoadBalancer Service')
        require(LAB['service_network']['cidr'] in service['spec'].get('loadBalancerSourceRanges', []), 'Gateway source ranges must include the service LAN')
        require(service['spec'].get('allocateLoadBalancerNodePorts') is False, 'Gateway must not allocate NodePorts')
        require(not any(p.get('nodePort') for p in service['spec']['ports']), 'Unexpected NodePort exposure')
        require(service['spec'].get('externalTrafficPolicy') == 'Cluster', 'L2 LB requires Cluster traffic policy')
        require([a.get('ip') for a in service.get('status', {}).get('loadBalancer', {}).get('ingress', [])] == [vip], 'Gateway VIP differs from the lab profile')
        policy = get('ciliuml2announcementpolicy', 'interview-service')
        require(policy['spec']['interfaces'] == ['^' + LAB['service_network']['interface'] + '$'], 'VIP announcement escaped the service NIC')
        cilium = get('configmap', 'cilium-config', 'kube-system')['data']
        require(cilium.get('enable-l2-announcements') == 'true', 'Cilium L2 announcements are disabled')
        require(cilium.get('gateway-api-hostnetwork-enabled') == 'false', 'Host-network Gateway is still enabled')
    route('keycloak', 'keycloak')
    route('argocd', 'argocd')
    if LAB.get('environment') in ('aws','vagrant'):
        for name in ('lab','platform','resume'):
            status=get('application',name,'argocd').get('status',{})
            require(status.get('sync',{}).get('status')=='Synced' and status.get('health',{}).get('status')=='Healthy'
                    and status.get('operationState',{}).get('phase')=='Succeeded',f'Argo CD {name} is not ready')
    if LAB.get('public_management') is not False:
        route('rook-ceph', 'ceph-dashboard')


def resume():
    pvc('resume', 'resume-content', '1Gi')
    for name in ('resume-web', 'resume-auth'):
        workload('resume', 'deployment', name)
    app = get('application', 'resume', 'argocd')
    status = app.get('status', {})
    require(status.get('sync', {}).get('status') == 'Synced'
            and status.get('health', {}).get('status') == 'Healthy', 'Argo CD resume is not Synced/Healthy')
    revision = status.get('sync', {}).get('revision', '')
    require(re.fullmatch(r'[0-9a-f]{40}', revision), 'Argo CD Git revision is missing')
    route('resume', 'resume')
    print('INFO Argo CD revision: ' + revision, flush=True)


def monitoring():
    pvc('rook-ceph', 'prometheus-data', '1Gi')
    workload('rook-ceph', 'deployment', 'interview-prometheus')
    workload('rook-ceph', 'deployment', 'rook-ceph-exporter-worker1')


CHECKS = dict(zip(STAGES, (cluster, storage, platform, resume, monitoring)))
DIAGNOSTICS = {
    'cluster': 'kubectl get nodes; kubectl -n kube-system get pods -o wide',
    'storage': 'kubectl -n rook-ceph get cephcluster,cephblockpool,pods; kubectl get sc',
    'platform': 'kubectl -n keycloak get pods,pvc; kubectl get gateway,httproute -A',
    'resume': 'kubectl -n resume get pods,pvc; kubectl -n argocd get application resume',
    'monitoring': 'kubectl -n rook-ceph get deployment/interview-prometheus,pvc/prometheus-data',
}


def run(stage='all', deep=False, wait_seconds=0):
    stages = STAGES if stage == 'all' else (stage,)
    for name in stages:
        deadline = time.monotonic() + wait_seconds
        while True:
            try:
                CHECKS[name]()
                print('PASS state: ' + name, flush=True)
                break
            except (CheckFailed, subprocess.TimeoutExpired) as error:
                if time.monotonic() >= deadline:
                    print('FAIL ' + name + ': ' + str(error), file=sys.stderr)
                    print('Inspect: ' + DIAGNOSTICS[name], file=sys.stderr)
                    return 1
                print('WAIT ' + name + ': ' + str(error), flush=True)
                time.sleep(min(5, max(0, deadline - time.monotonic())))
    if deep:
        scripts = {'platform': ['platform/verify.py'], 'resume': ['resume/verify.py'],
                   'monitoring': ['resume/monitoring.py', '--verify-only']}
        for name in stages:
            if name in scripts:
                script, *args = scripts[name]
                result = subprocess.run([sys.executable, str(ROOT / script), *args])
                if result.returncode:
                    print('FAIL functional check: ' + name, file=sys.stderr)
                    return 1
                print('PASS functional: ' + name, flush=True)
    print('PASS requested checks completed (no installation or restart)', flush=True)
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=(*STAGES, 'all'), default='all')
    parser.add_argument('--deep', action='store_true')
    parser.add_argument('--wait', type=int, default=0, metavar='SECONDS')
    args = parser.parse_args()
    if args.wait < 0:
        parser.error('--wait must be nonnegative')
    sys.exit(run(args.stage, args.deep, args.wait))
