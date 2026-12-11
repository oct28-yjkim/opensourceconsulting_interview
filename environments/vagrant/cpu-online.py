"""WSL의 up 마지막 단계: 부팅 후 CPU를 연결하고 lab.json의 CPU 개수를 확인한다."""
import json
from pathlib import Path
import subprocess
import sys
import uuid

runtime = Path(sys.argv[1]).resolve()
lab = json.loads((runtime / 'lab.json').read_text())


def guest(name, command):
    return subprocess.check_output(['vagrant', 'ssh', name, '-c', command], cwd=runtime, text=True).strip()


selected = sys.argv[2:] or list(lab['nodes'])
assert all(name in lab['nodes'] for name in selected), 'Unknown lab node'
for name in selected:
    node = lab['nodes'][name]
    previous_online = int(guest(name, 'nproc'))
    machine = str(uuid.UUID((runtime / '.vagrant/machines' / name / 'virtualbox/id').read_text().strip()))
    # present에는 연결됐지만 offline인 CPU도 포함된다. 이미 연결된 CPU는 다시 추가하지 않는다.
    present = set()
    for group in guest(name, 'cat /sys/devices/system/cpu/present').split(','):
        limits = [int(number) for number in group.split('-')]
        present.update(range(limits[0], limits[-1] + 1))
    for cpu in range(1, node['cpus']):
        if cpu not in present:
            subprocess.run(['VBoxManage', 'controlvm', machine, 'plugcpu', str(cpu)], check=True)
    command = ('set -e; for cpu in /sys/devices/system/cpu/cpu[0-9]*/online; do '
               'echo 1 | sudo tee "$cpu" >/dev/null; done; '
               f'test "$(nproc)" -eq {int(node["cpus"])}')
    guest(name, command)
    # kubelet caches CPU capacity at startup; refresh after hot-plug on an existing cluster.
    if name != 'bastion' and previous_online != node['cpus']:
        guest(name, 'if systemctl is-active --quiet kubelet; then sudo systemctl restart kubelet; fi')
    print(f'{name}: {node["cpus"]} CPUs online', flush=True)
