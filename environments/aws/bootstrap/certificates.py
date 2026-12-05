# 역할: 일회성 ACME 인증서 Job 실행
# 실행: bootstrap 또는 aws-lab certificates → Bastion
# 입출력·영향: Git 관리 CronJob → Job·TLS Secret 갱신; 첫 설치에만 --bootstrap 허용
"""Run a manual ACME Job from the Git-managed CronJob; bootstrap only on a fresh cluster."""
import argparse
import copy
import importlib.util
import json
import pathlib
import secrets
import yaml

ROOT=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('platform_install',ROOT.parent/'platform/install.py')
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

def install(staging=False,force_renewal=False,bootstrap=False):
    namespace='platform-gateway'
    current=p.kubectl('-n',namespace,'get','cronjob','acme-renewer','--ignore-not-found','-o','json',capture=True)
    if not current.strip():
        assert bootstrap, 'Run bootstrap before manual certificate jobs'
        application_crd=p.kubectl('get','crd','applications.argoproj.io','--ignore-not-found','-o','name',capture=True)
        if application_crd.strip():
            assert not p.kubectl('-n','argocd','get','application','platform','--ignore-not-found','-o','name',capture=True).strip(), 'GitOps owns renewal; restore its CronJob through Git'
        p.apply(list(yaml.safe_load_all((ROOT/'acme-bootstrap.yaml').read_text())))
        current=p.kubectl('-n',namespace,'get','cronjob','acme-renewer','-o','json',capture=True)
    for name in ('platform-tls','platform-tls-staging'):
        if not p.kubectl('-n',namespace,'get','secret',name,'--ignore-not-found','-o','name',capture=True).strip():
            p.kubectl('create','-f','-',data=json.dumps(p.make_secret(name,namespace,{'tls.crt':'','tls.key':''},'kubernetes.io/tls')))
    job_spec=copy.deepcopy(json.loads(current)['spec']['jobTemplate']['spec'])
    env=job_spec['template']['spec']['containers'][0]['env']
    for item in env:
        if item['name']=='ACME_STAGING': item['value']='true' if staging else 'false'
        if item['name']=='TARGET_SECRET': item['value']='platform-tls-staging' if staging else 'platform-tls'
    if force_renewal:
        env.append({'name':'ACME_FORCE_RENEWAL','value':'true'})
    name='acme-'+('staging' if staging else 'production')+'-'+secrets.token_hex(4)
    p.kubectl('create','-f','-',data=json.dumps({'apiVersion':'batch/v1','kind':'Job','metadata':{'name':name,'namespace':namespace},'spec':job_spec}))
    p.kubectl('-n',namespace,'wait','job/'+name,'--for=condition=Complete','--timeout=620s')
    p.kubectl('-n',namespace,'logs','job/'+name)
    print('PASS manual ACME job completed; Git-managed CronJob and RBAC unchanged',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--staging',action='store_true')
    parser.add_argument('--force-renewal',action='store_true')
    parser.add_argument('--bootstrap',action='store_true')
    args=parser.parse_args()
    install(args.staging,args.force_renewal,args.bootstrap)
