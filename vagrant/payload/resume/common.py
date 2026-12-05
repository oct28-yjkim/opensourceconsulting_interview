# 역할: 게시 도구의 공통 함수
# 실행: resume/publish.py가 import
# 입출력·영향: platform 모듈 → kubectl·대기 함수 제공; 독립 실행 명령이 아님
import importlib.util
import pathlib
import json
import time

ROOT = pathlib.Path(__file__).resolve().parent
PAYLOAD = ROOT.parent
# 파일 게시 작업에서 bootstrap의 kubectl·비공개 파일 함수를 재사용한다.
spec = importlib.util.spec_from_file_location('platform_install', PAYLOAD / 'platform/install.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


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
