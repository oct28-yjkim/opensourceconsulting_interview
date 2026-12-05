# 역할: 폐기된 설치 파일 복사본 제거
# 실행: stage 및 runtime/sync-runtime 내부 호출
# 입출력·영향: 고정 파일 목록 → payload 안의 해당 파일만 삭제; state·content 제외
"""Remove retired managed installer files only; retain private state and content."""
from pathlib import Path
root=Path(__file__).resolve().parent.parent
paths=['cluster.sh', 'platform.sh', 'platform/migrate-postgres-ceph.py', 'platform/resources.yaml', 'render-inventory.py', 'resume.sh', 'resume/ceph-values.yaml', 'resume/ceph.yaml', 'resume/csi-values.yaml', 'resume/install.py', 'resume/monitoring.yaml', 'resume/storage.py', 'setup-kubespray.sh', 'smoke.sh', 'smoke.yaml', 'time-sync.sh', 'aws/acme-renew.py']
for name in paths:
    target=root/name
    assert target.resolve().is_relative_to(root.resolve())
    if target.is_file():
        target.unlink()
print('Retired duplicate runtime installers removed; private state retained.')
