"""Prepare the lab's dedicated PostgreSQL disk; never reformat an existing FS."""
import json
import os
import pathlib
import re
import subprocess
import sys


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def main():
    assert os.geteuid() == 0, 'Run as root on worker2'
    assert run('hostname') == 'worker2', 'Wrong host'
    expected_bytes = int(sys.argv[1]) * 1024**3
    devices = json.loads(run('lsblk', '--json', '--bytes', '--output',
                             'NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINTS,SERIAL'))['blockdevices']
    candidates = [d for d in devices if d['type'] == 'disk' and int(d['size']) == expected_bytes]
    assert len(candidates) == 1, 'Expected exactly one dedicated disk of the configured size'
    disk = candidates[0]
    assert not disk.get('children'), 'Refusing a partitioned or LVM disk'
    assert disk.get('serial', '').startswith('VB'), 'Expected the Vagrant VirtualBox data disk'
    device = pathlib.Path(disk['path']).resolve()
    aliases = [p for p in pathlib.Path('/dev/disk/by-id').glob('ata-VBOX_HARDDISK_*')
               if p.resolve() == device]
    assert len(aliases) == 1, 'Expected one stable ATA disk ID'
    stable_device = str(aliases[0])
    mount = pathlib.Path('/var/lib/interview-postgres')
    mounted = [m for m in disk.get('mountpoints', []) if m]
    if mounted:
        assert str(mount) in mounted, 'Disk is used without the expected data mount'
        # Kubelet bind-mounts this local PV into the PostgreSQL Pod after install.
        for target in mounted:
            if target == str(mount):
                continue
            assert re.fullmatch(
                r'/var/lib/kubelet/pods/[0-9a-f-]{36}/volumes/'
                r'kubernetes\.io~local-volume/interview-keycloak-postgres', target), \
                'Disk is used by another mount'
            assert run('findmnt', '-n', '-o', 'FSROOT', '--mountpoint', target) == '/data', \
                'Unexpected local PV bind-mount source'
    if not disk.get('fstype'):
        signatures = json.loads(run('wipefs', '--no-act', '--json', stable_device))['signatures']
        assert not signatures, 'Refusing a disk with existing signatures'
        assert not mounted, 'Refusing to format a mounted disk'
        print(f'Formatting verified empty PostgreSQL disk: {stable_device}', flush=True)
        subprocess.run(['mkfs.ext4', '-L', 'interview-pg', stable_device], check=True)
    else:
        assert disk['fstype'] == 'ext4' and disk.get('label') == 'interview-pg', \
            'Refusing to adopt an unrelated filesystem'
    uuid = run('blkid', '-s', 'UUID', '-o', 'value', stable_device)
    assert uuid, 'Filesystem UUID missing'
    for target in mounted:
        assert run('findmnt', '-n', '-o', 'UUID', '--mountpoint', target) == uuid
    mount.mkdir(parents=True, exist_ok=True)
    if not mounted:
        assert not list(mount.iterdir()), 'Mount directory contains data on another filesystem'
    fstab = pathlib.Path('/etc/fstab')
    text = fstab.read_text()
    existing = [line for line in text.splitlines() if line and not line.startswith('#')
                and len(line.split()) > 1 and line.split()[1] == str(mount)]
    if existing:
        assert len(existing) == 1 and existing[0].split()[0] == f'UUID={uuid}', 'fstab conflict'
    else:
        with fstab.open('a') as out:
            out.write(f'\nUUID={uuid} {mount} ext4 defaults,nofail 0 2\n')
    if not mounted:
        subprocess.run(['mount', str(mount)], check=True)
    assert run('findmnt', '-n', '-o', 'UUID', '--target', str(mount)) == uuid
    data = mount / 'data'
    data.mkdir(exist_ok=True)
    os.chown(data, 999, 999)
    os.chmod(data, 0o700)
    marker = mount / '.interview-postgres-volume.json'
    marker.write_text(json.dumps({'uuid': uuid, 'disk_id': stable_device, 'size_bytes': expected_bytes}) + '\n')
    os.chmod(marker, 0o600)
    print(f'PostgreSQL volume ready: UUID={uuid}, path={data}', flush=True)


if __name__ == '__main__':
    main()
