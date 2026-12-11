# 역할: 검사 코드의 거짓 성공·변경 방지 테스트
# 실행: WSL unittest 또는 aws-code-check.sh
# 입출력·영향: mock 상태 → verify-lab 동작 검사; 실제 클러스터 접근 없음
"""Regression checks for false success and accidental changes during inspection."""
import contextlib
import importlib.util
import io
import pathlib
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('verify_lab', ROOT / 'common/bootstrap/verify-lab.py')
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class VerificationContract(unittest.TestCase):
    def run_quietly(self, *args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return verify.run(*args, **kwargs)

    def test_all_fails_when_required_monitoring_is_missing(self):
        checks = {s: mock.Mock() for s in verify.STAGES}
        checks['monitoring'].side_effect = verify.CheckFailed('prometheus-data not found')
        with mock.patch.dict(verify.CHECKS, checks), mock.patch.object(verify.subprocess, 'run') as commands:
            self.assertEqual(self.run_quietly('all', deep=True), 1)
            commands.assert_not_called()

    def test_state_mode_never_runs_functional_scripts(self):
        checks = {s: mock.Mock() for s in verify.STAGES}
        with mock.patch.dict(verify.CHECKS, checks), mock.patch.object(verify.subprocess, 'run') as commands:
            self.assertEqual(self.run_quietly('all'), 0)
            commands.assert_not_called()

    def test_failed_functional_check_is_not_success(self):
        with mock.patch.dict(verify.CHECKS, {'monitoring': mock.Mock()}), \
             mock.patch.object(verify.subprocess, 'run', return_value=mock.Mock(returncode=1)):
            self.assertEqual(self.run_quietly('monitoring', deep=True), 1)

    def test_stale_gateway_conditions_do_not_pass(self):
        obj = {'metadata': {'generation': 3}}
        old = [{'type': 'Programmed', 'status': 'True', 'observedGeneration': 2}]
        self.assertFalse(verify.conditions_ready(obj, old, ('Programmed',)))

    def test_unexpected_ceph_warning_requires_attention(self):
        obj = {'status': {'phase': 'Ready', 'ceph': {'health': 'HEALTH_WARN', 'details': {'OSD_DOWN': {}}}}}
        with mock.patch.object(verify, 'get', return_value=obj):
            self.assertRaises(verify.CheckFailed, verify.storage)

    def test_storage_follows_replaced_monitor_and_ignores_retired_one(self):
        def read(kind, name=None, namespace=None):
            if kind == 'cephcluster':
                return {'status': {'phase': 'Ready', 'ceph': {'health': 'HEALTH_OK'}}}
            if kind == 'cephblockpool':
                return {'status': {'phase': 'Ready'}}
            if kind == 'storageclass':
                return {'provisioner': 'rook-ceph.rbd.csi.ceph.com', 'reclaimPolicy': 'Retain'}
            return {'items': [
                {'metadata': {'name': 'rook-ceph-mon-a', 'labels': {'app': 'rook-ceph-mon'}}, 'spec': {'replicas': 0}},
                *[{'metadata': {'name': name, 'labels': {'app': app}}, 'spec': {'replicas': 1}}
                  for app, name in [('rook-ceph-mon', 'rook-ceph-mon-b'),
                                    ('rook-ceph-mgr', 'rook-ceph-mgr-b'),
                                    ('rook-ceph-osd', 'rook-ceph-osd-7')]]]}
        with mock.patch.object(verify, 'get', side_effect=read), mock.patch.object(verify, 'workload') as check:
            verify.storage()
        checked = {c.args[2] for c in check.call_args_list}
        self.assertIn('rook-ceph-mon-b', checked)
        self.assertIn('rook-ceph-osd-7', checked)
        self.assertNotIn('rook-ceph-mon-a', checked)

    def test_api_reader_only_builds_get_commands(self):
        result = mock.Mock(returncode=0, stdout='{"items": []}', stderr='')
        with mock.patch.object(verify.subprocess, 'run', return_value=result) as command:
            verify.get('pods', namespace='keycloak')
        args = command.call_args.args[0]
        self.assertIn('get', args)
        self.assertNotIn('apply', args)
        self.assertNotIn('secret', args)


if __name__ == '__main__':
    unittest.main()
