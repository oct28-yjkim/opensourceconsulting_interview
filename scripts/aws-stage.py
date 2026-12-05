"""Build the AWS runtime and GitOps overlay; keep content and credentials private."""
import json
import os
import pathlib
import secrets
import shutil
import subprocess
import yaml

os.umask(0o077)
ROOT=pathlib.Path('/home/yjkim/work/opensourceconsulting_interview-aws')
SOURCE=pathlib.Path('/mnt/c/Users/se4of/Documents/ChatGPT/Interview')
shutil.copy2(SOURCE/'README.md',ROOT/'README.md')
(ROOT/'README.md').chmod(0o644)
changed=['vagrant/payload/platform/install.py','vagrant/payload/platform/verify.py',
         'vagrant/payload/resume/common.py','vagrant/payload/resume/storage.py',
         'vagrant/payload/resume/check-ceph-disk.py','vagrant/payload/resume/install.py',
         'vagrant/payload/resume/monitoring.py','vagrant/payload/resume/verify.py',
         'vagrant/payload/verify-lab.py']
for path in changed:
    shutil.copy2(SOURCE/path,ROOT/path)
    (ROOT/path).chmod(0o644)
shutil.copytree(SOURCE/'aws',ROOT/'aws',dirs_exist_ok=True)
shutil.copytree(SOURCE/'infra/tests',ROOT/'infra/tests',dirs_exist_ok=True)
for path in (ROOT/'infra/tests').glob('*.hcl'):
    path.write_text(path.read_text().rstrip()+'\n')
    path.chmod(0o644)
for path in (SOURCE/'docs').glob('aws*.md'):
    target=ROOT/'docs'/path.name
    target.write_text(path.read_text().rstrip()+'\n')
    target.chmod(0o644)
for path in (ROOT/'aws').rglob('*'):
    if path.is_file(): path.chmod(0o755 if path.suffix=='.sh' else 0o644)
for path in (SOURCE/'scripts').glob('aws-*'):
    target=ROOT/'scripts'/path.name
    if not target.exists() or target.read_bytes()!=path.read_bytes():
        # A running shell keeps its old inode; never truncate an active script.
        temporary=target.with_name(target.name+'.sync-'+secrets.token_hex(4))
        shutil.copy2(path,temporary)
        temporary.chmod(0o755 if path.suffix=='.sh' else 0o644)
        temporary.replace(target)
runtime=ROOT/'.local/payload'
shutil.copytree(ROOT/'vagrant/payload',runtime,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
shutil.copytree(ROOT/'aws',runtime/'aws',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
lab=json.loads((ROOT/'.local/aws-lab.json').read_text())
(runtime/'lab.json').write_text(json.dumps(lab,indent=2)+'\n')
config=yaml.safe_load((runtime/'platform/config.yaml').read_text())
images=json.loads((ROOT/'.local/image-preflight/images.json').read_text())
certbot=next(i for i in images if i['image']=='certbot/certbot:v5.4.0')
base='https://'+lab['public_ip']
config.update({'public_url':base,'gateway_port':443,'tls_mode':'public',
    'keycloak_admin_url':'http://127.0.0.1:18081','ceph_dashboard_url':'http://127.0.0.1:17000/ceph-dashboard',
    'git_revision':'codex/aws-kubespray','gitops_path':'gitops/aws/resume',
    'certbot_image':certbot['image']+'@'+certbot['indexDigest']})
(runtime/'platform/config.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
gitops=ROOT/'gitops/aws/resume'
shutil.copytree(ROOT/'gitops/vagrant/resume',gitops,dirs_exist_ok=True)
text=(gitops/'resources.yaml').read_text()
text=text.replace('https://192.168.56.11:8443',base).replace('192.168.56.11:8443',lab['public_ip'])
text=text.replace("{name: X-Forwarded-Port, value: '8443'}","{name: X-Forwarded-Port, value: '443'}")
assert '192.168.56.' not in text
release=(SOURCE/'aws/gitops-release.txt').read_text().strip()
objects=list(yaml.safe_load_all(text))
for obj in objects:
    if obj['kind']=='Deployment':
        obj['spec']['template']['metadata'].setdefault('annotations',{})['lab.interview/aws-release']=release
text=yaml.safe_dump_all(objects,sort_keys=False)
(gitops/'resources.yaml').write_text(text)
if not (ROOT/'.local/github-publish-approved').exists():
    # Read an already published commit and apply public AWS environment values
    # inside the authorized AWS cluster. This performs no GitHub write.
    config['git_revision']=subprocess.check_output(['git','rev-parse','37eaae8'],cwd=ROOT,text=True).strip()
    config['gitops_path']='gitops/vagrant/resume'
    objects=list(yaml.safe_load_all(text))
    auth=next(o for o in objects if o['kind']=='Deployment' and o['metadata']['name']=='resume-auth')
    route=next(o for o in objects if o['kind']=='HTTPRoute' and o['metadata']['name']=='resume')
    config['gitops_patches']=[
        {'target':{'group':'apps','version':'v1','kind':'Deployment','name':'resume-auth'},
         'patch':json.dumps([{'op':'replace','path':'/spec/template/spec/containers/0/args',
                              'value':auth['spec']['template']['spec']['containers'][0]['args']}])},
        {'target':{'group':'gateway.networking.k8s.io','version':'v1','kind':'HTTPRoute','name':'resume'},
         'patch':json.dumps([{'op':'replace','path':'/spec/rules','value':route['spec']['rules']}])}]
(runtime/'platform/config.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
shutil.copytree(gitops,runtime/'resume/gitops',dirs_exist_ok=True)
content=runtime/'resume/content'
content.mkdir(parents=True,exist_ok=True)
source_content=SOURCE/'.local/resume-content'
for name in ['index.html','resume.pdf']:
    assert (source_content/name).is_file(), 'Private source content missing'
    shutil.copy2(source_content/name,content/name)
(content/'selection.json').write_text(json.dumps({'pdf':True})+'\n')
print('AWS runtime and GitOps overlay rendered; private HTML/PDF remain outside Git.')
