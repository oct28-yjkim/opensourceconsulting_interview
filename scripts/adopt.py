"""기존 체크아웃의 개인 상태를 새 경로로 복사한다. 클라우드와 VM은 변경하지 않는다."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def adopt(environment, old):
    os.umask(0o077)
    old = Path(old).expanduser().resolve()
    assert old != ROOT and (old/'.git').exists(), 'Pass the previous repository path'
    target = ROOT/'.local'/environment
    target.mkdir(parents=True,exist_ok=True,mode=0o700)

    def copy(source, destination):
        assert source.is_file(), f'Missing source: {source}'
        destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        if destination.exists():
            assert hashlib.sha256(source.read_bytes()).digest()==hashlib.sha256(destination.read_bytes()).digest(), f'Existing destination differs: {destination}'
            return
        shutil.copyfile(source,destination)
        destination.chmod(0o600)

    if environment=='aws':
        for name in ['interview-aws','interview-aws.pub','known_hosts','terraform-output.json']:
            copy(old/'.local'/name,target/name)
        copy(old/'infra/terraform.tfstate',target/'terraform.tfstate')
        copy(old/'infra/deployment.auto.tfvars.json',target/'deployment.auto.tfvars.json')
        # Reuse only the lock file, never a saved plan with obsolete working-directory paths.
        if (old/'infra/.terraform.lock.hcl').exists():
            copy(old/'infra/.terraform.lock.hcl', ROOT/'environments/aws/terraform/.terraform.lock.hcl')
    content = old/'.local/resume-content'
    if not content.exists():
        content = old/'.local/payload/resume/content'
    if content.exists():
        for name in ['index.html','resume.pdf','selection.json']:
            if (content/name).exists():copy(content/name,target/'resume-content'/name)
    print(f'{environment}: private state copied and checked. Use this main checkout for subsequent operations.')
    print('Original state retained as a backup; do not run Terraform from both checkouts.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('environment',choices=['aws','vagrant'])
    parser.add_argument('old_checkout')
    args=parser.parse_args()
    adopt(args.environment,args.old_checkout)
