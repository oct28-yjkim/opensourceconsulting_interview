# 역할: AWS 접속·inventory·실행값 생성
# 실행: aws-cluster.sh → WSL
# 입출력·영향: Terraform 출력 → inventory/aws/hosts.yaml·ssh_config·aws-lab.json; 로컬 파일 갱신
"""Render isolated AWS inventory and public configuration from Terraform output."""
import json
import os
import pathlib
import shutil
import yaml

os.umask(0o077)
ROOT=pathlib.Path(__file__).resolve().parent.parent
data=json.loads((ROOT/'.local/terraform-output.json').read_text())['lab']['value']
nodes=data['nodes']
key=ROOT/'.local/interview-aws'
ssh=ROOT/'.local/ssh_config'
ssh.write_text(f'''Host *
  User ubuntu
  IdentityFile {key}
  IdentitiesOnly yes
  StrictHostKeyChecking accept-new
  UserKnownHostsFile {ROOT}/.local/known_hosts
  ServerAliveInterval 30
  ServerAliveCountMax 4
Host interview-jump bastion
  HostName {nodes['bastion']['public_ip']}
Host cp1 worker1 worker2 10.42.10.*
  ProxyJump interview-jump
''' + ''.join(f'Host {n}\n  HostName {nodes[n]["private_ip"]}\n' for n in ('cp1','worker1','worker2')))
ssh.chmod(0o600)
hosts={n:{'ansible_host':nodes[n]['private_ip'],'ip':nodes[n]['private_ip'],'access_ip':nodes[n]['private_ip']} for n in ('cp1','worker1','worker2')}
hosts['worker1']['node_labels']={'lab.interview/edge':'true','lab.interview/storage':'true'}
hosts['worker2']['node_labels']={'lab.interview/application':'true'}
variables={'ansible_user':'ubuntu','ansible_ssh_private_key_file':str(key),
           'ansible_ssh_common_args':'-F '+str(ssh),'supplementary_addresses_in_ssl_keys':['127.0.0.1'],
           'kubeconfig_localhost':False,'kubectl_localhost':False}
groups={'kube_control_plane':{'hosts':{'cp1':{}}},'etcd':{'hosts':{'cp1':{}}},
        'kube_node':{'hosts':{'worker1':{},'worker2':{}}},
        'k8s_cluster':{'children':{'kube_control_plane':{},'kube_node':{}}}}
inventory={'all':{'hosts':hosts,'vars':variables,'children':groups}}
(ROOT/'inventory/aws/hosts.yaml').write_text(yaml.safe_dump(inventory,sort_keys=False))
common=yaml.safe_load((ROOT/'kubespray/group_vars/k8s_cluster.yml').read_text())
common['cilium_extra_values']['envoy']={'enabled':True,'securityContext':{'capabilities':{
    'keepCapNetBindService':True,'envoy':['NET_ADMIN','SYS_ADMIN','NET_BIND_SERVICE']}}}
(ROOT/'inventory/aws/group_vars/k8s_cluster.yml').write_text(yaml.safe_dump(common,sort_keys=False))
bootstrap=json.loads(json.dumps(inventory))
bootstrap['all']['hosts']['bastion']={'ansible_host':nodes['bastion']['public_ip']}
bootstrap['all']['children']['management']={'hosts':{'bastion':{}}}
(ROOT/'.local/bootstrap-hosts.yaml').write_text(yaml.safe_dump(bootstrap,sort_keys=False))
lab=json.loads((ROOT/'aws/lab-template.json').read_text())
lab.update({'environment':'aws','ssh_user':'ubuntu','ssh_key':'/home/ubuntu/.ssh/interview-lab',
            'public_ip':nodes['worker1']['public_ip'],'ceph_volume_id':data['volumes']['ceph'],
            'public_management':False})
for name,node in nodes.items(): lab['nodes'][name]['ip']=node['private_ip']
lab['nodes']['cp1']['memory_mb']=4096
lab['nodes']['worker2']['memory_mb']=8192
lab['nodes']['worker2'].pop('data_disk_gb',None)
lab['nodes']['worker2'].pop('data_disk_name',None)
(ROOT/'.local/aws-lab.json').write_text(json.dumps(lab,indent=2)+'\n')
print('Rendered AWS-only inventory, SSH configuration and runtime inputs.')
