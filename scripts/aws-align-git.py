# 역할: 원격 commit과 동일한 로컬 index 연결
# 실행: WSL, 게시 commit SHA 인수
# 입출력·영향: 원격 fetch·tree 일치 검사 → git reset --soft; 일반 설치에 사용하지 않음
"""Align this isolated local branch with an identical tree published by the connector."""
import pathlib
import subprocess
import sys
import re

root=pathlib.Path(__file__).resolve().parent.parent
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
