# 역할: DNS와 노드 간 Pod 통신 검사
# 실행: Bastion의 선택 검사
# 입출력·영향: 임시 Pod/Job 생성 → DNS·통신 검사 → 정리; 조회 전용 아님
"""Exercise DNS and cross-node Pod traffic with temporary isolated resources."""
import importlib.util
import json
import pathlib
import secrets

ROOT=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('platform_install',ROOT.parent/'platform/install.py')
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
name='aws-network-'+secrets.token_hex(5)
namespace='default'
security={'runAsNonRoot':True,'runAsUser':65532,'runAsGroup':65532,
          'seccompProfile':{'type':'RuntimeDefault'}}
container_security={'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,
                    'capabilities':{'drop':['ALL']}}

def pod(node, command):
    return {'restartPolicy':'Never','automountServiceAccountToken':False,
            'nodeSelector':{'kubernetes.io/hostname':node},'securityContext':security,
            'containers':[{'name':'probe','image':'busybox:1.37.0','command':['sh','-ec',command],
                           'securityContext':container_security,
                           'resources':{'requests':{'cpu':'5m','memory':'8Mi'},'limits':{'memory':'32Mi'}},
                           'volumeMounts':[{'name':'tmp','mountPath':'/tmp'}]}],
            'volumes':[{'name':'tmp','emptyDir':{'sizeLimit':'1Mi'}}]}

try:
    server=pod('worker1','printf cross-node-ok > /tmp/index.html; exec httpd -f -p 8080 -h /tmp')
    server['containers'][0]['readinessProbe']={'httpGet':{'path':'/','port':8080},'periodSeconds':2}
    p.apply({'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'namespace':namespace},'spec':server})
    p.kubectl('-n',namespace,'wait','pod/'+name,'--for=condition=Ready','--timeout=180s')
    address=json.loads(p.kubectl('-n',namespace,'get','pod',name,'-o','json',capture=True))['status']['podIP']
    client=pod('worker2',f'nslookup kubernetes.default.svc.cluster.local >/dev/null; '
               f'test "$(wget -T 10 -qO- http://{address}:8080/)" = cross-node-ok; echo PASS-DNS-and-cross-node-Pod-traffic')
    p.apply({'apiVersion':'batch/v1','kind':'Job','metadata':{'name':name,'namespace':namespace},
             'spec':{'backoffLimit':0,'activeDeadlineSeconds':180,'ttlSecondsAfterFinished':300,
                     'template':{'spec':client}}})
    p.kubectl('-n',namespace,'wait','job/'+name,'--for=condition=Complete','--timeout=190s')
    p.kubectl('-n',namespace,'logs','job/'+name)
finally:
    p.kubectl('-n',namespace,'delete','job',name,'--ignore-not-found','--wait=false')
    p.kubectl('-n',namespace,'delete','pod',name,'--ignore-not-found','--wait=false')
