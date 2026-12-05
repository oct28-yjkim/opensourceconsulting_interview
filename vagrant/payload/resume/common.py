import importlib.util
import pathlib
import json
import time

ROOT = pathlib.Path(__file__).resolve().parent
PAYLOAD = ROOT.parent
# 같은 이름의 resume/install.py와 혼동하지 않도록 플랫폼 모듈을 별도 이름 p로 읽는다.
spec = importlib.util.spec_from_file_location('platform_install', PAYLOAD / 'platform/install.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


# Bastion의 키로 lab.json에 적힌 노드에 접속한다.
def ssh(node):
    return ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=15', '-i', str(pathlib.Path.home() / '.ssh/interview-lab'),
            'vagrant@' + p.LAB['nodes'][node]['ip']]


# kubectl JSON 응답이 원하는 상태가 될 때까지 기다린다.
def wait_json(args, predicate, description, seconds=900):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = json.loads(p.kubectl(*args, '-o', 'json', capture=True))
        if predicate(value):
            print('Ready: ' + description, flush=True)
            return value
        time.sleep(5)
    raise RuntimeError('Timed out waiting for ' + description)


# Ceph CSI Pod가 실행될 노드를 제한하는 설정을 만든다.
def affinity(names):
    return {'nodeAffinity': {'requiredDuringSchedulingIgnoredDuringExecution': {
        'nodeSelectorTerms': [{'matchExpressions': [{'key': 'kubernetes.io/hostname',
            'operator': 'In', 'values': names}]}]}}}
