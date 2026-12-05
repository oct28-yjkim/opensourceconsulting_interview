"""Back up the existing AWS lab to .local/aws/backups and verify all transferred bytes."""
import datetime,hashlib,json,os,pathlib,shutil,subprocess,tarfile
os.umask(0o077)
root=pathlib.Path(__file__).resolve().parents[3]
local=root/'.local/aws'
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
folder=local/'backups'/stamp
folder.mkdir(parents=True,mode=0o700)
ssh=['ssh','-F',str(local/'ssh_config'),'bastion']
remote='/home/ubuntu/.local/share/interview-rebuild-backups/'+stamp
subprocess.run(['scp','-q','-F',str(local/'ssh_config'),str(pathlib.Path(__file__).with_name('rebuild-backup-remote.py')),
                'bastion:/tmp/interview-rebuild-backup.py'],check=True)
status={'phase':'backing-up','backupDirectory':str(folder),'destructionAuthorized':True,'infrastructureChanged':False}
(local/'rebuild-status.json').write_text(json.dumps(status,indent=2)+'\n')
subprocess.run(ssh+['/opt/interview/.venv/bin/python /tmp/interview-rebuild-backup.py '+stamp],check=True)
subprocess.run(['scp','-q','-r','-F',str(local/'ssh_config'),'bastion:'+remote+'/.',str(folder)],check=True)
manifest=json.loads((folder/'manifest.json').read_text())
assert manifest['databaseRestoreVerified']
for name,info in manifest['files'].items():
    path=folder/name
    assert path.resolve().parent==folder.resolve()
    assert path.stat().st_size==info['bytes'] and hashlib.sha256(path.read_bytes()).hexdigest()==info['sha256'],name
content=folder/'resume-content';content.mkdir(mode=0o700)
with tarfile.open(folder/'resume-content.tar') as archive:
    for name,value in manifest['contentSHA256'].items():
        assert name in ('index.html','resume.pdf')
        member=next(m for m in archive.getmembers() if m.name.removeprefix('./')==name)
        raw=archive.extractfile(member).read();assert hashlib.sha256(raw).hexdigest()==value
        (content/name).write_bytes(raw)
inputs=folder/'local-inputs';inputs.mkdir(mode=0o700)
for name in ('terraform.tfstate','deployment.auto.tfvars.json','terraform-output.json','ssh_config','known_hosts',
             'preservation-before.json','pvc-before.json','aws-lab.json'):
    if (local/name).is_file():shutil.copyfile(local/name,inputs/name)
if (local/'access/web-access.json').is_file():shutil.copyfile(local/'access/web-access.json',inputs/'web-access.json')
for path in folder.rglob('*'):
    path.chmod(0o700 if path.is_dir() else 0o600)
status.update(phase='backup-verified',backupVerified=True,databaseRestoreVerified=True,
    verifiedArchives=len(manifest['files']),contentFiles=list(manifest['contentSHA256']),
    nextStep='Review destroy plan for this Terraform state only')
(local/'rebuild-status.json').write_text(json.dumps(status,indent=2)+'\n')
print('PASS local backup verified: '+str(folder))
print('PASS application credentials retained privately; AWS credentials were not exported')
