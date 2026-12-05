"""Run on the old Bastion: private archives and a temporary PostgreSQL restore check."""
import hashlib,json,os,pathlib,re,subprocess,sys,tarfile
os.umask(0o077)
stamp=sys.argv[1]
assert re.fullmatch(r'\d{8}T\d{6}Z',stamp)
folder=pathlib.Path.home()/'.local/share/interview-rebuild-backups'/stamp
folder.mkdir(parents=True,mode=0o700)
k=str(pathlib.Path.home()/'.local/bin/kubectl')
def run(args,data=None):
    result=subprocess.run(args,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if result.returncode:
        (folder/'private-error.log').write_bytes(result.stderr)
        raise RuntimeError('Backup command failed; inspect private-error.log on Bastion')
    return result.stdout
def kube(*args,data=None):return run([k,*args],data)
def save(name,args):
    path=folder/name
    with path.open('wb') as output:
        result=subprocess.run(args,stdout=output,stderr=subprocess.PIPE)
    if result.returncode:
        (folder/'private-error.log').write_bytes(result.stderr)
        raise RuntimeError('Archive failed: '+name)
    assert path.stat().st_size>0,name
query="""SELECT (SELECT count(*) FROM realm),(SELECT count(*) FROM user_entity),
 (SELECT count(*) FROM client),(SELECT md5(string_agg(id||':'||username,',' ORDER BY id)) FROM user_entity),
 (SELECT md5(string_agg(id||':'||secret_data,',' ORDER BY id)) FROM credential);"""
def fingerprint(database):
    return kube('-n','keycloak','exec','postgres-0','--','psql','-U','postgres','-d',database,'-At','-c',query).decode().strip()
original=fingerprint('keycloak')
save('keycloak.dump',[k,'-n','keycloak','exec','postgres-0','--','pg_dump','-U','postgres','-d','keycloak','-Fc'])
dump=(folder/'keycloak.dump').read_bytes()
listing=kube('-n','keycloak','exec','-i','postgres-0','--','pg_restore','--list',data=dump)
assert b'TABLE DATA' in listing
temporary='rebuild_verify_'+stamp.lower()
try:
    kube('-n','keycloak','exec','postgres-0','--','createdb','-U','postgres','-O','keycloak',temporary)
    kube('-n','keycloak','exec','-i','postgres-0','--','pg_restore','-U','postgres','-d',temporary,'--no-owner','--exit-on-error',data=dump)
    assert fingerprint(temporary)==original,'Restored DB identities differ'
finally:
    kube('-n','keycloak','exec','postgres-0','--','dropdb','-U','postgres','--if-exists',temporary)
save('web-state.tar.gz',['tar','-C',str(pathlib.Path.home()/'.local/share/interview-lab'),'-czf','-','web'])
save('resume-content.tar',[k,'-n','resume','exec','deployment/resume-web','--','tar','-C','/usr/share/nginx/html','-cf','-','.'])
runtime=pathlib.Path('/opt/interview')
lab=json.loads((runtime/'lab.json').read_text())
save('acme-state.tar.gz',['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-i',lab['ssh_key'],
    lab['ssh_user']+'@'+lab['nodes']['worker1']['ip'],'sudo tar -C /var/lib/interview-acme -czf - .'])
expected={}
for line in kube('-n','resume','exec','deployment/resume-web','--','sha256sum','/usr/share/nginx/html/index.html','/usr/share/nginx/html/resume.pdf').decode().splitlines():
    value,name=line.split(maxsplit=1);expected[pathlib.Path(name).name]=value
with tarfile.open(folder/'resume-content.tar') as archive:
    for name,value in expected.items():
        member=next(m for m in archive.getmembers() if m.name.removeprefix('./')==name)
        assert member.isfile() and hashlib.sha256(archive.extractfile(member).read()).hexdigest()==value
with tarfile.open(folder/'web-state.tar.gz') as archive:
    assert {'web/secrets.json','web/resume/secrets.json','web/web-access.json'}.issubset(archive.getnames())
with tarfile.open(folder/'acme-state.tar.gz') as archive:
    assert any(m.isfile() and m.name.endswith('privkey1.pem') for m in archive.getmembers())
claims=json.loads(kube('get','pvc','-A','-o','json'))
(folder/'pvc.json').write_text(json.dumps(claims,indent=2)+'\n')
manifest={'timestampUTC':stamp,'databaseRestoreVerified':True,'databaseFingerprint':original,'contentSHA256':expected,
    'files':{p.name:{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in folder.iterdir() if p.is_file()}}
(folder/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('PASS current AWS DB restore check and private DB/content/web/ACME archives created',flush=True)
