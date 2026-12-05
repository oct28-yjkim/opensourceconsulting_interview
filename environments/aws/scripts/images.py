# 역할: ARM64 이미지 사전 검사
# 실행: WSL .venv/bin/python, prepare 다음
# 입출력·영향: GitOps·공식 차트·레지스트리 → .local/aws/image-preflight/images.json; EC2 생성 없음
"""Verify public container images and record ARM64 manifests before EC2 creation."""
import hashlib
import json
import pathlib
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[3]
CACHE = ROOT / '.local/aws/image-preflight'
CACHE.mkdir(parents=True, exist_ok=True)
HEADERS = {'Accept': ', '.join([
    'application/vnd.oci.image.index.v1+json',
    'application/vnd.docker.distribution.manifest.list.v2+json',
    'application/vnd.oci.image.manifest.v1+json',
    'application/vnd.docker.distribution.manifest.v2+json'])}


def checked_download(url, filename, checksum):
    path = CACHE / filename
    if not path.exists():
        with urllib.request.urlopen(url, timeout=90) as response:
            path.write_bytes(response.read())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == checksum, f'Checksum failed: {filename}'
    return path


def registry_get(url, headers):
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
        auth = dict(re.findall(r'(\w+)="([^"]*)"', error.headers.get('WWW-Authenticate', '')))
        realm = auth.pop('realm')
        with urllib.request.urlopen(realm + '?' + urllib.parse.urlencode(auth), timeout=60) as response:
            token = json.load(response)
        headers['Authorization'] = 'Bearer ' + (token.get('token') or token['access_token'])
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)


def inspect(image):
    first, sep, rest = image.partition('/')
    if not sep or ('.' not in first and ':' not in first and first != 'localhost'):
        registry, name = 'registry-1.docker.io', image
    else:
        registry, name = first, rest
    if registry == 'docker.io':
        registry = 'registry-1.docker.io'
    if registry == 'registry-1.docker.io' and '/' not in name:
        name = 'library/' + name
    if '@' in name:
        name, reference = name.rsplit('@', 1)
        name = name.rsplit(':', 1)[0] if ':' in name else name
    elif ':' in name:
        name, reference = name.rsplit(':', 1)
    else:
        reference = 'latest'
    headers = dict(HEADERS)
    base = f'https://{registry}/v2/{name}'
    with registry_get(base + '/manifests/' + reference, headers) as response:
        raw = response.read()
        digest = response.headers.get('Docker-Content-Digest') or 'sha256:' + hashlib.sha256(raw).hexdigest()
    data = json.loads(raw)
    platforms = []
    if 'manifests' in data:
        for manifest in data['manifests']:
            platform = manifest.get('platform', {})
            platforms.append(platform.get('os', '') + '/' + platform.get('architecture', ''))
    else:
        with registry_get(base + '/blobs/' + data['config']['digest'], headers) as response:
            config = json.load(response)
        platforms.append(config['os'] + '/' + config['architecture'])
    assert 'linux/arm64' in platforms, f'ARM64 unavailable: {image}: {platforms}'
    print('PASS ARM64 ' + image, flush=True)
    return {'image': image, 'indexDigest': digest, 'platforms': sorted(set(platforms))}


inventory=yaml.safe_load((ROOT/'common/inventory/group_vars/k8s_cluster.yml').read_text())
bootstrap=yaml.safe_load((ROOT/'gitops/bootstrap/values.yaml').read_text())
kube=inventory['kube_version']; cilium=inventory['cilium_version']
images={f'registry.k8s.io/{name}:v{kube}' for name in ['kube-apiserver','kube-controller-manager','kube-scheduler']}
images.update(f'quay.io/cilium/{name}:v{cilium}' for name in ['cilium','operator-generic'])
config = yaml.safe_load((ROOT / 'common/bootstrap/platform/config.yaml').read_text())
argo = checked_download(
    f"https://raw.githubusercontent.com/argoproj/argo-cd/{config['argocd_version']}/manifests/install.yaml",
    'argocd.yaml', config['argocd_manifest_sha256'])
rook = checked_download(f"https://charts.rook.io/release/rook-ceph-{bootstrap['rookVersion']}.tgz", 'rook.tgz',
                        '5d586451f848870bfab5dcd8804ed59c0ceb61c5b2cffd14268127dd4b33eaab')
csi = checked_download(f"https://github.com/ceph/ceph-csi-operator/releases/download/v{bootstrap['csiVersion']}/ceph-csi-drivers-{bootstrap['csiVersion']}.tgz",
                       'csi.tgz', '5fd7eabfd47a45139bad212c7aeb561e1f934973a2332540154b65035c4b7bd6')
texts = [argo.read_text()]
for chart,namespace in [('platform','rook-ceph'),('resume','resume')]:
    texts.append(subprocess.check_output([str(ROOT/'.tools/bin/helm'),'template','interview-'+chart,str(ROOT/'gitops'/chart),
        '-n',namespace,'-f',str(ROOT/'environments/aws/values.yaml'),'--set','cephDisk=/dev/preflight-only'],text=True))
for name,chart,values in [('rook-ceph',rook,'rook-values.yaml'),('ceph-csi-drivers',csi,'csi-values.yaml')]:
    texts.append(subprocess.check_output([str(ROOT/'.tools/bin/helm'),'template',name,str(chart),
        '-n','rook-ceph','--include-crds','--kube-version',kube,
        '-f',str(ROOT/'gitops/platform'/values)],text=True))


def collect(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == 'image' and isinstance(value, str) and value and '__' not in value:
                images.add(value)
            if isinstance(value, str) and re.fullmatch(r'(?:[a-z0-9.-]+\.[a-z]+(?::\d+)?/)[\w./-]+:[\w.-]+(?:@sha256:[a-f0-9]+)?', value):
                images.add(value)
            collect(value)
    elif isinstance(obj, list):
        for value in obj:
            collect(value)


for text in texts:
    for obj in yaml.safe_load_all(text):
        collect(obj)
results = [inspect(image) for image in sorted(images)]
(CACHE / 'images.json').write_text(json.dumps(results, indent=2) + '\n')
print(f'PASS {len(results)} public images support linux/arm64; digests recorded.')
