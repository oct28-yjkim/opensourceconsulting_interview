"""Remove retired managed installer files only; retain private state and content."""
from pathlib import Path
root=Path(__file__).resolve().parent.parent
paths=['resume/install.py', 'resume/storage.py', 'resume/ceph.yaml', 'resume/ceph-values.yaml', 'resume/csi-values.yaml', 'resume/monitoring.yaml', 'platform/resources.yaml', 'platform/migrate-postgres-ceph.py', 'resume.sh', 'aws/acme-renew.py']
for name in paths:
    target=root/name
    assert target.resolve().is_relative_to(root.resolve())
    if target.is_file():
        target.unlink()
print('Retired duplicate runtime installers removed; private state retained.')
