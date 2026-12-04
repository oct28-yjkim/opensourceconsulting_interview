"""Generate a Kubespray inventory from the same VM definitions as Vagrant."""
import json
import pathlib


def inventory(lab):
    nodes = lab['nodes']
    hosts = {name: {'ansible_host': nodes[name]['ip'], 'ip': nodes[name]['ip'],
                    'access_ip': nodes[name]['ip']} for name in ('cp1', 'worker1', 'worker2')}
    hosts['worker1']['node_labels'] = {'lab.interview/edge': 'true', 'lab.interview/storage': 'true'}
    hosts['worker2']['node_labels'] = {'lab.interview/application': 'true'}
    return {'all': {'hosts': hosts, 'vars': {
        # --become on the playbook respects tasks that explicitly disable sudo.
        'ansible_user': 'vagrant',
        'ansible_ssh_private_key_file': '/home/vagrant/.ssh/interview-lab',
        'ansible_ssh_common_args': '-o StrictHostKeyChecking=accept-new -o IdentitiesOnly=yes',
        'kubeconfig_localhost': True, 'kubectl_localhost': True,
        'supplementary_addresses_in_ssl_keys': ['127.0.0.1'],
    }, 'children': {
        'kube_control_plane': {'hosts': {'cp1': {}}},
        'etcd': {'hosts': {'cp1': {}}},
        'kube_node': {'hosts': {'worker1': {}, 'worker2': {}}},
        'k8s_cluster': {'children': {'kube_control_plane': {}, 'kube_node': {}}}
    }}}


if __name__ == '__main__':
    root = pathlib.Path(__file__).resolve().parent
    data = json.loads((root / 'lab.json').read_text())
    target = root / 'inventory/hosts.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    # JSON is valid YAML; Ansible's YAML inventory plugin accepts .json files.
    target.write_text(json.dumps(inventory(data), indent=2) + '\n')
