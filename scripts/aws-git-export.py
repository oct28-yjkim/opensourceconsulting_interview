# 역할: Git index를 API 전송 형식으로 내보내기
# 실행: aws-snapshot.sh → WSL
# 입출력·영향: 검토한 index → .local/github-export.json; 민감 파일·키 패턴 차단
"""Export the reviewed public Git index for the connected GitHub Git-data API."""
import json
import pathlib
import re
import subprocess

root=pathlib.Path(__file__).resolve().parent.parent
def git(*args):
    return subprocess.check_output(['git',*args],cwd=root,text=True).strip()
parent=(root/'.local/github-head').read_text().strip() if (root/'.local/github-head').exists() else git('rev-parse','HEAD')
names=git('diff','--cached','--no-renames',parent,'--name-only').splitlines()
entries=[]
for name in names:
    assert not re.search(r'(^|/)(\.local|\.tools|\.cache|\.venv|\.terraform)/',name)
    assert not name.endswith(('.pdf','.dump','.tfstate','.tfvars.json','.key','.pem'))
    if not git('ls-files','-s','--',name):
        entries.append({'path':name,'mode':'100644','type':'blob','sha':None})
        continue
    content=subprocess.check_output(['git','show',':'+name],cwd=root).decode()
    assert not re.search(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',content)
    assert not re.search(r'^-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----',content,re.M)
    mode=git('ls-files','-s','--',name).split()[0]
    entries.append({'path':name,'mode':mode,'type':'blob','content':content})
result={'base_commit':parent,'base_tree':git('rev-parse',parent+'^{tree}'),
        'expected_tree':git('write-tree'),'tree_elements':entries}
(root/'.local/github-export.json').write_text(json.dumps(result))
print(f'Prepared {len(entries)} reviewed public files for GitHub; private files excluded.')
