"""Cross-check the VM network, generated inventory and Gateway test path."""
import importlib.util
import ipaddress
import json
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('render_inventory', ROOT / 'vagrant/payload/render-inventory.py')
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


class LabContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = json.loads((ROOT / 'vagrant/lab.json').read_text())
        cls.inventory = renderer.inventory(cls.lab)['all']
        cls.common = yaml.safe_load((ROOT / 'kubespray/group_vars/k8s_cluster.yml').read_text())
        cls.manifests = list(yaml.safe_load_all((ROOT / 'vagrant/payload/smoke.yaml').read_text()))

    def test_control_plane_and_two_workers_only(self):
        self.assertEqual(set(self.inventory['hosts']), {'cp1', 'worker1', 'worker2'})
        self.assertEqual(set(self.inventory['children']['etcd']['hosts']), {'cp1'})
        self.assertEqual(set(self.inventory['children']['kube_node']['hosts']), {'worker1', 'worker2'})
        for name, host in self.inventory['hosts'].items():
            self.assertEqual(host['ansible_host'], self.lab['nodes'][name]['ip'])
            self.assertEqual(host['ip'], host['access_ip'])
            self.assertNotEqual(host['ip'], '10.0.2.15')

    def test_memory_and_separate_data_disks(self):
        self.assertEqual(set(self.lab['nodes']), {'cp1', 'worker1', 'worker2', 'bastion'})
        active = list(self.lab['nodes'].values())
        self.assertLessEqual(sum(n['memory_mb'] for n in active), 20 * 1024)
        self.assertEqual(self.lab['nodes']['worker1']['data_disk_gb'], 20)
        self.assertEqual(self.lab['nodes']['worker2']['data_disk_gb'], 5)
        self.assertNotIn('data_disk_gb', self.lab['nodes']['cp1'])

    def test_nonoverlapping_networks(self):
        host_network = ipaddress.ip_network('192.168.56.0/24')
        for key in ('kube_pods_subnet', 'kube_service_addresses'):
            self.assertFalse(host_network.overlaps(ipaddress.ip_network(self.common[key])))
        addresses = [n['ip'] for n in self.lab['nodes'].values()]
        self.assertEqual(len(addresses), len(set(addresses)))
        self.assertTrue(all(ipaddress.ip_address(a) in host_network for a in addresses))

    def test_gateway_crosses_nodes_without_api_token(self):
        gateway = next(m for m in self.manifests if m['kind'] == 'Gateway')
        pod = next(m for m in self.manifests if m['kind'] == 'Deployment')['spec']['template']['spec']
        self.assertEqual(gateway['spec']['listeners'][0]['port'], 8080)
        selector = self.common['cilium_extra_values']['gatewayAPI']['hostNetwork']['nodes']['matchLabels']
        for key, value in selector.items():
            self.assertEqual(self.inventory['hosts']['worker1']['node_labels'].get(key), value)
            self.assertNotEqual(self.inventory['hosts']['worker2']['node_labels'].get(key), value)
        self.assertEqual(pod['nodeSelector']['kubernetes.io/hostname'], 'worker2')
        self.assertFalse(pod['automountServiceAccountToken'])
        self.assertEqual(pod['serviceAccountName'], 'service-resume')
        self.assertTrue(self.common['cilium_kube_proxy_replacement'])

    def test_api_access_uses_dedicated_key_with_host_verification(self):
        variables = self.inventory['vars']
        self.assertNotIn('StrictHostKeyChecking=no', variables['ansible_ssh_common_args'])
        self.assertNotIn('insecure_private_key', variables['ansible_ssh_private_key_file'])
        self.assertNotIn('bastion', self.inventory['hosts'])


if __name__ == '__main__':
    unittest.main()
