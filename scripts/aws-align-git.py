"""Align this isolated local branch with an identical tree published by the connector."""
import pathlib
import subprocess
import sys
import re

root=pathlib.Path('/home/yjkim/work/opensourceconsulting_interview-aws')
expected=sys.argv[1]
assert re.fullmatch(r'[a-f0-9]{40}',expected)
def git(*args):
    return subprocess.check_output(['git',*args],cwd=root,text=True).strip()
subprocess.run(['git','fetch','origin','codex/aws-kubespray'],cwd=root,check=True)
assert git('rev-parse','refs/remotes/origin/codex/aws-kubespray')==expected
assert git('rev-parse',expected+'^{tree}')==git('write-tree'), 'Published tree differs from reviewed index'
subprocess.run(['git','reset','--soft',expected],cwd=root,check=True)
(root/'.local/github-head').write_text(expected+'\n')
print('Verified and aligned GitHub commit '+expected)
