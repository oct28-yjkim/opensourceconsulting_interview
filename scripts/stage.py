"""공통 bootstrap과 환경 설정을 조립한다. 키·VM·PVC·Terraform 상태는 수정하지 않는다."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlsplit
import yaml

ROOT = Path(__file__).resolve().parents[1]


def stage(environment, target=None):
    os.umask(0o077)
    source = ROOT / 'environments' / environment
    local = ROOT / '.local' / environment
    runtime = Path(target).resolve() if target else local / 'payload'
    runtime.mkdir(parents=True, exist_ok=True)
    values = yaml.safe_load((source / 'values.yaml').read_text())
    assert values['environment'] == environment
    url = urlsplit(values['baseURL'])
    assert url.scheme == 'https' and url.hostname and not url.path
    assert (url.port or 443) == values['gatewayPort']
    lab_file = source / 'lab.json' if environment == 'vagrant' else local / 'aws-lab.json'
    lab = json.loads(lab_file.read_text())
    assert lab['environment'] == environment and lab['nodes']['worker1']['ip'] == values['edgeIP']
    if environment == 'aws':
        assert url.hostname == lab['public_ip'], 'Set environments/aws/values.yaml baseURL to the Terraform EIP, commit and push before bootstrap'
    elif values.get('loadBalancer', {}).get('enabled'):
        network = lab['service_network']
        assert url.hostname == values['loadBalancer']['address'] == network['vip']
        assert values['loadBalancer']['poolStart'] == network['pool_start']
        assert values['loadBalancer']['poolStop'] == network['pool_stop']
        assert values['loadBalancer']['interface'] == network['interface']
        import ipaddress
        subnet = ipaddress.ip_network(network['cidr'])
        for name in ('worker1', 'worker2'):
            assert ipaddress.ip_address(lab['nodes'][name]['service_ip']) in subnet
            assert ipaddress.ip_address(lab['nodes'][name]['ip']) not in subnet
        assert ipaddress.ip_address(network['pool_start']) <= ipaddress.ip_address(network['vip']) <= ipaddress.ip_address(network['pool_stop'])
        assert all(network['vip'] != node.get('service_ip') for node in lab['nodes'].values())
    else:
        assert url.hostname == values['edgeIP']
    expected = set()

    def copy_tree(folder, prefix=''):
        for path in folder.rglob('*'):
            if not path.is_file() or '__pycache__' in path.parts:
                continue
            name = (Path(prefix) / path.relative_to(folder)).as_posix()
            destination = runtime / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
            expected.add(name)

    copy_tree(ROOT / 'common/bootstrap')
    copy_tree(ROOT / 'gitops/resume/files', 'resume/gitops')
    shutil.copyfile(ROOT/'gitops/resume/templates/seed.yaml', runtime/'resume/gitops/seed.yaml')
    expected.add('resume/gitops/seed.yaml')
    copy_tree(source / 'bootstrap', 'aws' if environment == 'aws' else '')
    copy_tree(ROOT / 'common/inventory', 'inventory/common')
    copy_tree(source / 'inventory', 'inventory/environment')
    for name, path in [('versions.json', ROOT/'versions.json'), ('requirements.txt', ROOT/'requirements.txt')]:
        shutil.copyfile(path, runtime/name)
        expected.add(name)
    (runtime/'lab.json').write_text(json.dumps(lab, indent=2)+'\n')
    config = yaml.safe_load((runtime/'platform/config.yaml').read_text())
    config.update(public_url=values['baseURL'], gateway_port=values['gatewayPort'],
                  git_revision=yaml.safe_load((ROOT/'gitops/bootstrap/values.yaml').read_text())['revision'],
                  tls_mode='public' if values['acme']['enabled'] else 'local')
    if not values['publicManagement']:
        config.update(keycloak_admin_url='http://127.0.0.1:18081', ceph_dashboard_url='http://127.0.0.1:17000/ceph-dashboard')
    if values['acme']['enabled']:
        config['certbot_image'] = values['acme']['image']
        rendered = subprocess.check_output([str(ROOT/'.tools/bin/helm'), 'template', 'interview-platform',
            str(ROOT/'gitops/platform'), '-n', 'rook-ceph', '-f', str(source/'values.yaml'),
            '--set', 'cephDisk=/dev/checked-at-bootstrap', '--show-only', 'templates/acme.yaml'], text=True)
        (runtime/'aws/acme-bootstrap.yaml').write_text(rendered)
        expected.add('aws/acme-bootstrap.yaml')
    (runtime/'platform/config.yaml').write_text(yaml.safe_dump(config, sort_keys=False))
    expected.update(['lab.json', 'platform/config.yaml'])

    # Private content is optional; an absent local file never selects the public sample over a private resume.
    content = local/'resume-content'
    if (content/'index.html').exists():
        destination = runtime/'resume/content'
        destination.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name in ['index.html', 'resume.pdf']:
            if (content/name).exists():
                shutil.copyfile(content/name, destination/name)
                (destination/name).chmod(0o600)
        (destination/'selection.json').write_text(json.dumps({'pdf':(content/'resume.pdf').exists()})+'\n')
    # Only files recorded by the previous source staging are eligible for removal.
    manifest = runtime/'.source-files'
    previous = set(manifest.read_text().splitlines()) if manifest.exists() else set()
    for name in previous - expected:
        path = runtime/name
        assert path.resolve().is_relative_to(runtime.resolve()) and not path.is_symlink()
        if path.is_file() and not name.startswith('resume/content/'):
            path.unlink()
    manifest.write_text('\n'.join(sorted(expected))+'\n')
    for path in runtime.rglob('*.sh'):
        if path.relative_to(runtime).as_posix() in expected:
            path.chmod(0o755)
    print(f'{environment}: runtime source prepared at {runtime}; existing private data retained.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('environment', choices=['vagrant','aws'])
    parser.add_argument('--target')
    args = parser.parse_args()
    stage(args.environment, args.target)
