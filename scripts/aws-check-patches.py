"""Ensure the existing Git revision plus AWS patches renders the intended app."""
import json
import pathlib
import shutil
import subprocess
import yaml

root=pathlib.Path('/home/yjkim/work/opensourceconsulting_interview-aws')
config=yaml.safe_load((root/'.local/payload/platform/config.yaml').read_text())
target=root/'.local/kustomize-validation'
shutil.copytree(root/'gitops/vagrant/resume',target,dirs_exist_ok=True)
kustomization=yaml.safe_load((target/'kustomization.yaml').read_text())
kustomization['patches']=config['gitops_patches']
(target/'kustomization.yaml').write_text(yaml.safe_dump(kustomization))
def render(path):
    output=subprocess.check_output([str(root/'.tools/bin/kubectl'),'kustomize',str(path)],text=True)
    objects=list(yaml.safe_load_all(output))
    return {o['kind']+'/'+o['metadata']['name']:o for o in objects}
assert render(target)==render(root/'gitops/aws/resume'), 'AWS environment patches do not match the intended manifest'
print('PASS existing published Git commit + AWS environment patches = intended AWS GitOps resources.')
