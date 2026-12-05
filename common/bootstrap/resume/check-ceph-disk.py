# 역할: Ceph EBS 볼륨 식별·안전 검사
# 실행: platform/install.py가 worker1에서 sudo Python으로 호출
# 입출력·영향: 용량·EBS ID·NVMe serial → 전용 디스크 경로 또는 실패; 포맷하지 않음
"""Select only the lab's dedicated raw disk; never wipe an existing disk."""
import json
import os
import pathlib
import subprocess
import sys


def run(*args):
    return subprocess.check_output(args, text=True).strip()


assert os.geteuid() == 0 and run('hostname') == 'worker1'
size = int(sys.argv[1]) * 1024**3
volume_id = sys.argv[2] if len(sys.argv) > 2 else None
if volume_id:
    import re
    assert re.fullmatch(r'vol-[a-f0-9]{17}', volume_id), 'Invalid EBS volume ID'
disks = json.loads(run('lsblk', '-J', '-b', '-o',
                      'PATH,SIZE,TYPE,FSTYPE,MOUNTPOINTS,SERIAL'))['blockdevices']
candidates = [d for d in disks if d['type'] == 'disk' and int(d['size']) == size
              and (not volume_id or d.get('serial', '').strip() == volume_id.replace('-', ''))]
assert len(candidates) == 1, 'Expected exactly one dedicated Ceph disk'
disk = candidates[0]
assert disk.get('serial', '').startswith('vol' if volume_id else 'VB')
assert not disk.get('children'), 'Refusing a partitioned disk'
assert not any(disk.get('mountpoints', [])), 'Refusing a mounted disk'
device = pathlib.Path(disk['path']).resolve()
pattern = 'nvme-Amazon_Elastic_Block_Store_' + volume_id.replace('-', '') if volume_id else 'ata-VBOX_HARDDISK_*'
aliases = [p for p in pathlib.Path('/dev/disk/by-id').glob(pattern)
           if p.resolve() == device]
assert len(aliases) == 1
identity = {'path': str(aliases[0]), 'serial': disk['serial'], 'size_bytes': size}
marker = pathlib.Path('/var/lib/interview-lab/ceph-disk.json')
if marker.exists():
    assert json.loads(marker.read_text()) == identity, 'Ceph disk identity changed'
    assert disk.get('fstype') in (None, '', 'ceph_bluestore'), 'Unexpected filesystem'
else:
    assert not disk.get('fstype'), 'Expected a blank Ceph disk'
    assert not json.loads(run('wipefs', '--no-act', '--json', str(aliases[0])))['signatures']
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(identity) + '\n')
    marker.chmod(0o600)
print(str(aliases[0]))
