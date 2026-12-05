# 역할: 세 Application과 Hook 성공 확인
# 실행: Bastion /opt/interview/.venv/bin/python
# 입출력·영향: Kubernetes 상태 → Synced·Healthy·Succeeded 검사; 설치 없음
"""Verify the three AWS Applications and ordered successful hooks."""
import json
import pathlib
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'resume'))
from common import p
for name in ('lab','platform','resume'):
    app=json.loads(p.kubectl('-n','argocd','get','application',name,'-o','json',capture=True))
    status=app['status']
    assert status['sync']['status']=='Synced' and status['health']['status']=='Healthy',name
    operation=status['operationState']
    assert operation['phase']=='Succeeded',name
    assert not status.get('conditions'),name
    for resource in operation.get('syncResult',{}).get('resources',[]):
        if resource.get('hookType'):
            assert resource.get('hookPhase')=='Succeeded',(name,resource.get('name'))
    print('PASS Argo CD '+name+': Synced/Healthy, successful operation and hooks')
