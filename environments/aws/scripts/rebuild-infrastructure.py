"""Plan/apply an explicitly authorized full lab rebuild, after verified private backups."""
import argparse,hashlib,json,os,pathlib,subprocess
root=pathlib.Path(__file__).resolve().parents[3]
local=root/'.local/aws'
os.umask(0o077)
os.environ['PATH']=str(root/'.tools/bin')+os.pathsep+os.environ.get('PATH','')
tf=['terraform','-chdir='+str(root/'environments/aws/terraform')]
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):return json.loads(path.read_text())
def aws(*args):return json.loads(subprocess.check_output(['aws',*args,'--output','json'],text=True))
def status(**fields):
    path=local/'rebuild-status.json';value=read(path);value.update(fields);path.write_text(json.dumps(value,indent=2)+'\n')
def backup():
    report=read(local/'rebuild-status.json')
    assert report.get('backupVerified') and report.get('databaseRestoreVerified')
    folder=pathlib.Path(report['backupDirectory']).resolve()
    assert folder.is_relative_to((local/'backups').resolve())
    manifest=read(folder/'manifest.json')
    assert manifest['databaseRestoreVerified']
    for name,entry in manifest['files'].items():
        path=folder/name;assert path.resolve().parent==folder and digest(path)==entry['sha256']
    return folder
def guard_account():
    expected=read(local/'deployment.auto.tfvars.json')['aws_account_id']
    actual=aws('sts','get-caller-identity')['Account']
    assert actual==expected and len(expected)==12,'Wrong AWS account'
    return actual
def nodes():
    lab=read(local/'terraform-output.json')['lab']['value']
    assert set(lab['nodes'])=={'bastion','cp1','worker1','worker2'}
    ids=[n['instance_id'] for n in lab['nodes'].values()]
    actual=[n for r in aws('ec2','describe-instances','--instance-ids',*ids)['Reservations'] for n in r['Instances']]
    assert len(actual)==4
    project=read(local/'deployment.auto.tfvars.json').get('project','interview-lab')
    assert all({t['Key']:t['Value'] for t in n['Tags']}.get('Project')==project for n in actual)
    return ids
def command(args,log):
    with log.open('w') as output:
        result=subprocess.run(args,stdout=output,stderr=subprocess.STDOUT)
    if result.returncode:raise RuntimeError('Command failed; inspect '+str(log))
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('action',choices=['plan-destroy','apply-destroy'])
parser.add_argument('--approved-rebuild',action='store_true')
args=parser.parse_args()
assert args.approved_rebuild,'Full EC2/Ceph deletion requires explicit rebuild authorization'
folder=backup();account=guard_account()
plan=local/'rebuild-destroy.tfplan'
review_path=local/'rebuild-destroy-review.json'
if args.action=='plan-destroy':
    ids=nodes();before=read(local/'terraform.tfstate')
    addresses={}
    for resource in before['resources']:
        if resource['mode']!='managed':continue
        for instance in resource['instances']:
            address=resource['type']+'.'+resource['name']
            if 'index_key' in instance:address+='['+json.dumps(instance['index_key'])+']'
            addresses[address]=instance['attributes']['id']
    override=root/'environments/aws/terraform/rebuild_override.tf'
    assert not override.exists(),'Unexpected existing Terraform override'
    contents='resource "aws_ebs_volume" "data" {\n  lifecycle { prevent_destroy = false }\n}\n'
    try:
        override.write_text(contents)
        command(tf+['plan','-destroy','-input=false','-var-file='+str(local/'deployment.auto.tfvars.json'),'-out='+str(plan)],local/'rebuild-destroy-plan.log')
    finally:
        assert override.read_text()==contents,'Override modified by another process'
        override.unlink()
    raw=subprocess.check_output(tf+['show','-json',str(plan)])
    (local/'rebuild-destroy-plan.json').write_bytes(raw)
    parsed=json.loads(raw)
    changes=[r for r in parsed.get('resource_changes',[]) if r['mode']=='managed']
    assert {r['address'] for r in changes}==set(addresses),'Destroy scope differs from this state'
    assert all(r['change']['actions']==['delete'] and r['change']['before']['id']==addresses[r['address']] for r in changes)
    assert len([r for r in changes if r['type']=='aws_instance'])==4
    assert len([r for r in changes if r['type']=='aws_ebs_volume'])==1
    assert len([r for r in changes if r['type']=='aws_eip'])==2
    review={'account':account,'backupDirectory':str(folder),'planSHA256':digest(plan),
        'stateSHA256':digest(local/'terraform.tfstate'),'instanceIDs':ids,'resources':addresses}
    review_path.write_text(json.dumps(review,indent=2)+'\n')
    status(phase='destroy-plan-reviewed',destroyResources=len(changes),destroyInstances=4,destroyDataVolumes=1,
           destroyEIPs=2,deleteProtectionRestoredInSource=True)
    print('PASS destroy plan matches only '+str(len(changes))+' managed resources in the preserved lab state')
    print('Scope: EC2 4, OS EBS 4, Ceph EBS 1, EIP 2 and associated lab VPC resources')
    print('PASS source prevent_destroy remains enabled; no resource has been stopped/deleted')
else:
    review=read(review_path)
    assert digest(plan)==review['planSHA256'] and digest(local/'terraform.tfstate')==review['stateSHA256']
    assert review['account']==account and str(folder)==review['backupDirectory']
    assert set(nodes())==set(review['instanceIDs'])
    status(phase='stopping-old-instances',infrastructureChanged=True)
    aws('ec2','stop-instances','--instance-ids',*review['instanceIDs'])
    subprocess.run(['aws','ec2','wait','instance-stopped','--instance-ids',*review['instanceIDs']],check=True)
    print('PASS old lab instances stopped before detaching the data disk',flush=True)
    status(phase='destroying-reviewed-state')
    command(tf+['apply','-input=false',str(plan)],local/'rebuild-destroy-apply.log')
    assert not any(r.get('instances') for r in read(local/'terraform.tfstate').get('resources',[]) if r['mode']=='managed')
    status(phase='old-infrastructure-destroyed',destroyComplete=True,nextStep='Run documented fresh preflight/prepare/images/plan/apply')
    print('PASS old lab Terraform resources deleted; backups and local key originals retained',flush=True)
