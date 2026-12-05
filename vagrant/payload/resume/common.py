# 역할: 원격 명령·Kubernetes 대기 함수
# 실행: AWS 검사·게시 도구가 import
# 입출력·영향: platform 모듈·lab → 공통 함수 제공; 독립 실행 명령이 아님
import importlib.util
import pathlib
import json
import time

ROOT = pathlib.Path(__file__).resolve().parent
PAYLOAD = ROOT.parent
spec = importlib.util.spec_from_file_location('platform_install', PAYLOAD / 'platform/install.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def verify_stage(stage, wait_seconds=60):
    p.command([str(PAYLOAD / '.venv/bin/python'), str(PAYLOAD / 'verify-lab.py'),
               '--stage', stage, '--wait', str(wait_seconds)])


def ssh(node):
    return ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=15', '-i', p.LAB.get('ssh_key', str(pathlib.Path.home() / '.ssh/interview-lab')),
            p.LAB.get('ssh_user', 'vagrant') + '@' + p.LAB['nodes'][node]['ip']]


def wait_json(args, predicate, description, seconds=900):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = json.loads(p.kubectl(*args, '-o', 'json', capture=True))
        if predicate(value):
            print('Ready: ' + description, flush=True)
            return value
        time.sleep(5)
    raise RuntimeError('Timed out waiting for ' + description)


def affinity(names):
    return {'nodeAffinity': {'requiredDuringSchedulingIgnoredDuringExecution': {
        'nodeSelectorTerms': [{'matchExpressions': [{'key': 'kubernetes.io/hostname',
            'operator': 'In', 'values': names}]}]}}}
