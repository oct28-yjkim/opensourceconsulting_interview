"""Bootstrap and exercise ACME jobs before enabling the renewal CronJob."""
import argparse
import copy
import importlib.util
import json
import pathlib
import secrets

ROOT=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('platform_install',ROOT.parent/'platform/install.py')
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def install(staging=False, force_renewal=False):
    namespace='platform-gateway'
    p.apply({'apiVersion':'v1','kind':'Namespace','metadata':{'name':namespace,
        'labels':{'lab.interview/web-exposed':'true'}}})
    for name in ('platform-tls','platform-tls-staging'):
        if not p.kubectl('-n',namespace,'get','secret',name,'--ignore-not-found','-o','name',capture=True).strip():
            p.kubectl('create','-f','-',data=json.dumps(p.make_secret(name,namespace,
                {'tls.crt':'','tls.key':''},secret_type='kubernetes.io/tls')))
    p.apply([
        {'apiVersion':'v1','kind':'ServiceAccount','metadata':{'name':'acme-renewer','namespace':namespace}},
        {'apiVersion':'rbac.authorization.k8s.io/v1','kind':'Role','metadata':{'name':'acme-renewer','namespace':namespace},
         'rules':[{'apiGroups':[''],'resources':['secrets'],'resourceNames':['platform-tls','platform-tls-staging'],
                   'verbs':['get','patch','update']}]},
        {'apiVersion':'rbac.authorization.k8s.io/v1','kind':'RoleBinding','metadata':{'name':'acme-renewer','namespace':namespace},
         'subjects':[{'kind':'ServiceAccount','name':'acme-renewer','namespace':namespace}],
         'roleRef':{'apiGroup':'rbac.authorization.k8s.io','kind':'Role','name':'acme-renewer'}},
        {'apiVersion':'v1','kind':'ConfigMap','metadata':{'name':'acme-renewer','namespace':namespace},
         'data':{'renew.py':(ROOT/'acme-renew.py').read_text()}}
    ])
    pod={'restartPolicy':'Never','serviceAccountName':'acme-renewer','hostNetwork':True,
         'dnsPolicy':'ClusterFirstWithHostNet','nodeSelector':{'kubernetes.io/hostname':'worker1'},
         'securityContext':{'runAsUser':0,'seccompProfile':{'type':'RuntimeDefault'}},
         'containers':[{'name':'certbot','image':p.CONFIG['certbot_image'],
            'command':['python','/scripts/renew.py'],
            'env':[{'name':'PUBLIC_IP','value':p.LAB['public_ip']},
                   {'name':'ACME_STAGING','value':'true' if staging else 'false'},
                   {'name':'TARGET_SECRET','value':'platform-tls-staging' if staging else 'platform-tls'}],
            'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,
                               'capabilities':{'drop':['ALL'],'add':['NET_BIND_SERVICE']}},
            'resources':{'requests':{'cpu':'50m','memory':'96Mi'},'limits':{'memory':'512Mi'}},
            'volumeMounts':[{'name':n,'mountPath':m} for n,m in
                           [('state','/state'),('work','/work'),('logs','/logs'),('tmp','/tmp')]]+
                          [{'name':'scripts','mountPath':'/scripts','readOnly':True}]}],
         'volumes':[{'name':'state','hostPath':{'path':'/var/lib/interview-acme','type':'Directory'}},
                    {'name':'scripts','configMap':{'name':'acme-renewer','defaultMode':292}}]+
                   [{'name':n,'emptyDir':{'sizeLimit':'64Mi'}} for n in ('work','logs','tmp')]}
    job_spec={'backoffLimit':1,'activeDeadlineSeconds':600,'ttlSecondsAfterFinished':86400,
              'template':{'spec':pod}}
    manual_job_spec=copy.deepcopy(job_spec)
    if force_renewal:
        manual_job_spec['template']['spec']['containers'][0]['env'].append(
            {'name':'ACME_FORCE_RENEWAL','value':'true'})
    job_name='acme-'+('staging' if staging else 'production')+'-'+secrets.token_hex(4)
    p.kubectl('create','-f','-',data=json.dumps({'apiVersion':'batch/v1','kind':'Job',
        'metadata':{'name':job_name,'namespace':namespace},'spec':manual_job_spec}))
    p.kubectl('-n',namespace,'wait','job/'+job_name,'--for=condition=Complete','--timeout=620s')
    p.kubectl('-n',namespace,'logs','job/'+job_name)
    if not staging:
        p.apply({'apiVersion':'batch/v1','kind':'CronJob','metadata':{'name':'acme-renewer','namespace':namespace},
            'spec':{'schedule':'17 */6 * * *','concurrencyPolicy':'Forbid','suspend':False,
                    'startingDeadlineSeconds':1800,'successfulJobsHistoryLimit':1,'failedJobsHistoryLimit':2,
                    'jobTemplate':{'spec':job_spec}}})
    print('PASS '+('staging IP certificate' if staging else 'production IP certificate and six-hour renewal schedule'),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--staging',action='store_true')
    parser.add_argument('--force-renewal',action='store_true',help='One manual renewal test; scheduled jobs keep their normal expiry checks')
    args=parser.parse_args()
    install(args.staging,args.force_renewal)
