import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
PAYLOAD = ROOT.parent
spec = importlib.util.spec_from_file_location('platform_install', PAYLOAD / 'platform/install.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def affinity(names):
    return {'nodeAffinity': {'requiredDuringSchedulingIgnoredDuringExecution': {
        'nodeSelectorTerms': [{'matchExpressions': [{'key': 'kubernetes.io/hostname',
            'operator': 'In', 'values': names}]}]}}}
