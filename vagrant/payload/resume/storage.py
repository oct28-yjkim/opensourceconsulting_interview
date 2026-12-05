"""Install Rook/Ceph prerequisites independently of identity and the website."""
import hashlib
import os
import pathlib
import subprocess
import sys
import urllib.request

import yaml
from common import ROOT, p, affinity, ssh, wait_json, verify_stage

ROOK_VERSION = 'v1.21.3'
ROOK_SHA = '5d586451f848870bfab5dcd8804ed59c0ceb61c5b2cffd14268127dd4b33eaab'
# Keep the existing chart cache path across the code split.
STATE = p.STATE / 'resume'


def storage():
    volume_arg = (' ' + p.LAB['ceph_volume_id']) if p.LAB.get('environment') == 'aws' else ''
    disk = p.command(ssh('worker1') + [f'sudo python3 - {p.LAB["nodes"]["worker1"]["data_disk_gb"]}' + volume_arg],
                     (ROOT/'check-ceph-disk.py').read_text(), capture=True).strip()
    assert disk.startswith('/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_' if volume_arg else '/dev/disk/by-id/ata-VBOX_HARDDISK_VB')
    for node in ['worker1', 'worker2']:
        p.command(ssh(node) + ['sudo modprobe rbd'])
    helm = pathlib.Path.home()/'.local/bin/helm'
    if not helm.exists():
        binary = subprocess.check_output(ssh('cp1') + ['cat /usr/local/bin/helm'])
        helm.write_bytes(binary)
        helm.chmod(0o755)
    chart = STATE/f'rook-ceph-{ROOK_VERSION}.tgz'
    if not chart.exists():
        with urllib.request.urlopen(f'https://charts.rook.io/release/rook-ceph-{ROOK_VERSION}.tgz', timeout=90) as response:
            chart.write_bytes(response.read())
    assert hashlib.sha256(chart.read_bytes()).hexdigest() == ROOK_SHA, 'Rook chart checksum mismatch'
    rendered = p.command([str(helm), 'template', 'rook-ceph', str(chart), '-n', 'rook-ceph',
                          '--include-crds', '--kube-version', '1.36.4', '-f', str(ROOT/'ceph-values.yaml')], capture=True)
    objects = [o for o in yaml.safe_load_all(rendered) if o and
               not o.get('metadata', {}).get('annotations', {}).get('helm.sh/hook')]
    # The separate driver chart supplies both Driver CRs and their scoped RBAC.
    csi_chart=STATE/'ceph-csi-drivers-1.1.0.tgz'
    if not csi_chart.exists():
        with urllib.request.urlopen('https://github.com/ceph/ceph-csi-operator/releases/download/v1.1.0/ceph-csi-drivers-1.1.0.tgz',timeout=90) as response:
            csi_chart.write_bytes(response.read())
    assert hashlib.sha256(csi_chart.read_bytes()).hexdigest()=='5fd7eabfd47a45139bad212c7aeb561e1f934973a2332540154b65035c4b7bd6'
    csi_rendered=p.command([str(helm),'template','ceph-csi-drivers',str(csi_chart),'-n','rook-ceph',
                           '-f',str(ROOT/'csi-values.yaml')],capture=True)
    objects.extend(o for o in yaml.safe_load_all(csi_rendered) if o)
    crds = [o for o in objects if o['kind'] == 'CustomResourceDefinition']
    p.apply(crds)
    for obj in crds:
        p.kubectl('wait', 'crd/'+obj['metadata']['name'], '--for=condition=Established', '--timeout=120s')
    output = []
    for obj in objects:
        if obj['kind'] == 'CustomResourceDefinition':
            continue
        if obj['kind'] == 'Driver':
            if 'cephfs' in obj['metadata']['name'] or 'nfs' in obj['metadata']['name']:
                continue
            ds = obj.setdefault('spec', {})
            ds.setdefault('controllerPlugin', {}).update({'replicas': 1, 'affinity': affinity(['worker2'])})
            ds.setdefault('nodePlugin', {}).update({'affinity': affinity(['worker1','worker2'])})
            for key, containers in [('nodePlugin', ['plugin','registrar','liveness']),
                                    ('controllerPlugin', ['plugin','provisioner','attacher','resizer','snapshotter','liveness'])]:
                ds[key]['resources'] = {c: {'requests': {'cpu': '10m', 'memory': '32Mi'},
                    'limits': {'memory': '384Mi' if c == 'plugin' else '128Mi'}} for c in containers}
        output.append(obj)
    p.apply(output)
    p.kubectl('-n', 'rook-ceph', 'rollout', 'status', 'deployment/rook-ceph-operator', '--timeout=600s')
    text = (ROOT/'ceph.yaml').read_text().replace('__CEPH_DISK__', disk)
    objects = list(yaml.safe_load_all(text))
    if p.LAB.get('public_management') is False:
        objects = [o for o in objects if o['kind'] != 'HTTPRoute']
    cluster=next(o for o in objects if o['kind']=='CephCluster')
    cluster['spec']['dashboard'].update({
        'prometheusEndpoint':'http://interview-prometheus.rook-ceph.svc.cluster.local:9090',
        'prometheusEndpointSSLVerify':True})
    if p.LAB.get('environment') == 'aws':
        cluster['spec']['security']['cephx']['csi']['keyType']='aes256k'
    p.apply(objects)
    wait_json(['-n','rook-ceph','get','cephcluster','rook-ceph'],
              lambda v: v.get('status',{}).get('phase')=='Ready', 'Ceph cluster', 1200)
    wait_json(['-n','rook-ceph','get','cephblockpool','resume-pool'],
              lambda v: v.get('status',{}).get('phase')=='Ready', 'resume RBD pool')
    if p.LAB.get('environment') == 'aws':
        p.command([sys.executable,str(ROOT.parent/'aws/ceph-security.py')])


def main():
    verify_stage('cluster')
    os.umask(0o077)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    p.apply({'apiVersion':'v1','kind':'Namespace','metadata':{'name':'rook-ceph','labels':{
        'lab.interview/web-exposed':'true','app.kubernetes.io/managed-by':'interview-lab',
        'pod-security.kubernetes.io/enforce':'privileged'}}})
    storage()
    verify_stage('storage', wait_seconds=600)


if __name__ == '__main__':
    main()
