# 역할: 개인 이력서 명시적 교체
# 실행: lab publish → Bastion
# 입출력·영향: resume/content → 기존 파일 백업·쓰기 Pod/Job·PVC 교체·해시 확인
"""HTML과 PDF를 하나의 임시 Job으로 Ceph에 복사한다. 웹 서버는 계속 읽기 전용이다."""
import argparse
import hashlib
import json
import secrets
import subprocess

from common import ROOT, p, wait_json


def publish_content(replace=False):
    # 실제 파일은 Git 밖에 있다. PDF를 실수로 샘플 HTML로 대체하지 않도록 확인한다.
    state = p.STATE / 'resume'
    selected = json.loads((ROOT / 'content/selection.json').read_text())['pdf']
    if not selected and (state / 'pdf-sha256').exists():
        raise RuntimeError('Restore .local/resume-content before publishing the existing private resume')
    # HTML은 기존 설치와 같은 UTF-8/LF로 읽는다. PDF는 원본 바이트 그대로 보존한다.
    files = {'index.html': (ROOT / 'content/index.html').read_text(encoding='utf-8').encode('utf-8')}
    if selected:
        data = (ROOT / 'content/resume.pdf').read_bytes()
        assert data.startswith(b'%PDF-') and 0 < len(data) <= 16 * 1024 * 1024
        files['resume.pdf'] = data

    # 작업 전용 Pod만 볼륨에 쓸 수 있다. 같은 worker2에 배치해 기존 RBD 마운트를 사용한다.
    name = 'resume-publish-' + secrets.token_hex(5)
    job = {
        'apiVersion': 'batch/v1', 'kind': 'Job',
        'metadata': {'name': name, 'namespace': 'resume'},
        'spec': {
            'backoffLimit': 0, 'activeDeadlineSeconds': 300, 'ttlSecondsAfterFinished': 300,
            'template': {'spec': {
                'restartPolicy': 'Never', 'automountServiceAccountToken': False,
                'nodeSelector': {'kubernetes.io/hostname': 'worker2'},
                'securityContext': {
                    'runAsNonRoot': True, 'runAsUser': 101, 'runAsGroup': 101, 'fsGroup': 101,
                    'seccompProfile': {'type': 'RuntimeDefault'},
                },
                'containers': [{
                    'name': 'writer', 'image': 'busybox:1.37.0',
                    'command': ['sh', '-ec', 'while [ ! -f /tmp/done ]; do sleep 1; done'],
                    'securityContext': {
                        'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True,
                        'capabilities': {'drop': ['ALL']},
                    },
                    'resources': {'requests': {'cpu': '10m', 'memory': '16Mi'}, 'limits': {'memory': '64Mi'}},
                    'volumeMounts': [{'name': 'content', 'mountPath': '/target'}, {'name': 'tmp', 'mountPath': '/tmp'}],
                }],
                'volumes': [
                    {'name': 'content', 'persistentVolumeClaim': {'claimName': 'resume-content'}},
                    {'name': 'tmp', 'emptyDir': {'sizeLimit': '1Mi'}},
                ],
            }},
        },
    }
    p.apply(job)
    try:
        pods = wait_json(['-n', 'resume', 'get', 'pods', '-l', 'job-name=' + name],
                         lambda value: bool(value['items']), 'content writer Pod', 60)
        pod = pods['items'][0]['metadata']['name']
        p.kubectl('-n', 'resume', 'wait', 'pod/' + pod, '--for=condition=Ready', '--timeout=120s')
        execute = [p.KUBECTL, '-n', 'resume', 'exec', '-i', pod, '--', 'sh', '-ec']

        for filename, data in files.items():
            target = '/target/' + filename
            digest = hashlib.sha256(data).hexdigest()
            # 명시적으로 교체할 때만 기존 파일을 Bastion의 비공개 폴더에 백업한다.
            if replace:
                old = subprocess.run(execute + [f'if [ -f {target} ]; then cat {target}; fi'],
                                     input=b'', capture_output=True, check=True).stdout
                if old:
                    backup = state / ('backup-' + hashlib.sha256(old).hexdigest() + '.' + filename.split('.')[-1])
                    backup.write_bytes(old)
                    backup.chmod(0o600)

            # 표준입력으로 전송하므로 Git·ConfigMap·명령 인자에 개인정보가 들어가지 않는다.
            temporary = '/target/.' + name + '-' + filename
            script = f"trap 'rm -f {temporary}' EXIT; cat >{temporary}; "
            script += f"echo '{digest}  {temporary}' | sha256sum -c - >/dev/null; chmod 0444 {temporary}; "
            if replace:
                script += f'mv {temporary} {target}'
            else:
                # 일반 재설치는 기존 내용이 다르면 중단한다. 파일 교체는 publish 명령만 한다.
                script += f'if [ -f {target} ]; then cmp {temporary} {target}; else mv {temporary} {target}; fi'
            subprocess.run(execute + [script], input=data, capture_output=True, check=True)
            state_file = 'content-sha256' if filename == 'index.html' else 'pdf-sha256'
            p.private_write(state / state_file, digest + '\n')
            print('Stored and verified: ' + filename, flush=True)

        p.kubectl('-n', 'resume', 'exec', pod, '--', 'touch', '/tmp/done')
        p.kubectl('-n', 'resume', 'wait', 'job/' + name, '--for=condition=Complete', '--timeout=60s')
    finally:
        p.kubectl('-n', 'resume', 'delete', 'job', name, '--ignore-not-found', '--wait=false')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Back up and replace the private resume files')
    parser.add_argument('--replace', action='store_true', required=True)
    parser.parse_args()
    publish_content(replace=True)
