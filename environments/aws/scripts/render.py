"""Terraform 출력에서 접속 정보만 생성한다. 추적 중인 inventory/values 파일은 수정하지 않는다."""
import json
import os
from pathlib import Path
import yaml

os.umask(0o077)
ROOT = Path(__file__).resolve().parents[3]
local = ROOT/'.local/aws'
data = json.loads((local/'terraform-output.json').read_text())['lab']['value']
nodes = data['nodes']
key = local/'interview-aws'
ssh = local/'ssh_config'
addresses = ' '.join(nodes[n]['private_ip'] for n in ('cp1','worker1','worker2'))
ssh.write_text(f'''Host *
  User ubuntu
  IdentityFile {key}
  IdentitiesOnly yes
  StrictHostKeyChecking accept-new
  UserKnownHostsFile {local}/known_hosts
  ServerAliveInterval 30
  ServerAliveCountMax 4
Host interview-jump bastion
  HostName {nodes['bastion']['public_ip']}
Host cp1 worker1 worker2 {addresses}
  ProxyJump interview-jump
''' + ''.join(f'Host {n}\n  HostName {nodes[n]["private_ip"]}\n' for n in ('cp1','worker1','worker2')))
ssh.chmod(0o600)
hosts = {n:{'ansible_host':nodes[n]['private_ip'], 'ip':nodes[n]['private_ip'],
            'access_ip':nodes[n]['private_ip']} for n in ('cp1','worker1','worker2')}
hosts['worker1']['node_labels'] = {'lab.interview/edge':'true','lab.interview/storage':'true'}
hosts['worker2']['node_labels'] = {'lab.interview/application':'true'}
variables = {'ansible_user':'ubuntu','ansible_ssh_private_key_file':str(key),
             'ansible_ssh_common_args':'-F '+str(ssh),'supplementary_addresses_in_ssl_keys':['127.0.0.1'],
             'kubeconfig_localhost':False,'kubectl_localhost':False}
groups = {'kube_control_plane':{'hosts':{'cp1':{}}}, 'etcd':{'hosts':{'cp1':{}}},
          'kube_node':{'hosts':{'worker1':{},'worker2':{}}},
          'k8s_cluster':{'children':{'kube_control_plane':{},'kube_node':{}}}}
inventory = {'all':{'hosts':hosts,'vars':variables,'children':groups}}
(local/'inventory').mkdir(exist_ok=True)
(local/'inventory/hosts.yaml').write_text(yaml.safe_dump(inventory,sort_keys=False))
bootstrap = json.loads(json.dumps(inventory))
bootstrap['all']['hosts']['bastion'] = {'ansible_host':nodes['bastion']['public_ip']}
bootstrap['all']['children']['management'] = {'hosts':{'bastion':{}}}
(local/'bootstrap-hosts.yaml').write_text(yaml.safe_dump(bootstrap,sort_keys=False))
sizes = data.get('volume_sizes')
if not sizes:
    # Previous installations predate the new output field. Read the same volume from preserved state.
    state = json.loads((local/'terraform.tfstate').read_text())
    sizes = {item['index_key']:item['attributes']['size'] for resource in state['resources']
             if resource['type']=='aws_ebs_volume' for item in resource['instances']}
lab = {'environment':'aws','ssh_user':'ubuntu','ssh_key':'/home/ubuntu/.ssh/interview-lab',
       'public_ip':nodes['worker1']['public_ip'],'ceph_volume_id':data['volumes']['ceph'],
       'public_management':False,'nodes':{name:{'ip':node['private_ip']} for name,node in nodes.items()}}
lab['nodes']['worker1']['data_disk_gb'] = sizes['ceph']
(local/'aws-lab.json').write_text(json.dumps(lab,indent=2)+'\n')
print('AWS inventory, SSH config and lab facts generated in .local/aws.')
