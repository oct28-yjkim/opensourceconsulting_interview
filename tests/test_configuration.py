"""환경 분리·GitOps 순서·기존 PVC 계약이 깨지면 배포 전에 실패한다."""
from pathlib import Path
import subprocess
import importlib.util
import tempfile
import contextlib
import io
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def render(chart, environment, *extra):
    result = subprocess.run([str(ROOT/'.tools/bin/helm'),'template','interview-'+chart,
        str(ROOT/'gitops'/chart),'-f',str(ROOT/'environments'/environment/'values.yaml'),
        '--set','cephDisk=/dev/verified-test-disk',*extra],capture_output=True,text=True,check=True)
    return [obj for obj in yaml.safe_load_all(result.stdout) if obj]


class ConfigurationContract(unittest.TestCase):
    def test_staging_preserves_private_content_and_supplies_first_install_sample(self):
        spec=importlib.util.spec_from_file_location('stage', ROOT/'scripts/stage.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            runtime=Path(directory)
            content=runtime/'resume/content';content.mkdir(parents=True)
            (content/'unmanaged-private.txt').write_text('retain this private input')
            (runtime/'.source-files').write_text('resume/content/unmanaged-private.txt\nplatform/obsolete.py\n')
            (runtime/'platform').mkdir();(runtime/'platform/obsolete.py').write_text('# retired code')
            with contextlib.redirect_stdout(io.StringIO()):module.stage('vagrant',runtime)
            self.assertEqual((content/'unmanaged-private.txt').read_text(),'retain this private input')
            self.assertFalse((runtime/'platform/obsolete.py').exists())
            self.assertTrue((runtime/'resume/gitops/index.html').is_file())
            self.assertTrue((runtime/'resume/gitops/seed.yaml').is_file())

    def test_environment_is_required_for_parent(self):
        result = subprocess.run([str(ROOT/'.tools/bin/helm'),'template',str(ROOT/'gitops/bootstrap'),
            '--set','cephDisk=/dev/test'],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)

    def test_children_read_the_same_profile_without_address_override(self):
        for environment in ['vagrant','aws']:
            with self.subTest(environment=environment):
                apps={obj['metadata']['name']:obj for obj in render('bootstrap',environment)}
                self.assertEqual(set(apps),{'platform','resume'})
                self.assertEqual(apps['platform']['metadata']['annotations']['argocd.argoproj.io/sync-wave'],'10')
                self.assertEqual(apps['resume']['metadata']['annotations']['argocd.argoproj.io/sync-wave'],'20')
                source=next(s for s in apps['platform']['spec']['sources'] if s.get('path')=='gitops/platform')
                self.assertEqual(set(source['helm']['valuesObject']),{'cephDisk'})
                self.assertIn(environment,source['helm']['valueFiles'][0])
                self.assertIn(environment,apps['resume']['spec']['source']['helm']['valueFiles'][0])
                self.assertEqual(apps['resume']['spec']['source']['targetRevision'],'main')

    def test_profile_controls_identity_callbacks_and_acme(self):
        for environment in ['vagrant','aws']:
            with self.subTest(environment=environment):
                platform=render('platform',environment,'--set','baseURL=https://203.0.113.42:8443','--set','gatewayPort=8443')
                resume=render('resume',environment,'--set','baseURL=https://203.0.113.42:8443','--set','gatewayPort=8443')
                serialized=yaml.safe_dump_all(platform+resume)
                self.assertNotIn('https://52.79.136.74',serialized)
                self.assertNotIn('https://192.168.56.11',serialized)
                self.assertIn('https://203.0.113.42:8443/auth/realms/interview',serialized)
                if environment=='aws':
                    cron=next(o for o in platform if o['kind']=='CronJob')
                    self.assertIn('203.0.113.42',yaml.safe_dump(cron))

    def test_storage_names_and_restricted_resume_survive_both_environments(self):
        expected={('keycloak','postgres-data-ceph'):'4Gi',('rook-ceph','prometheus-data'):'1Gi',('resume','resume-content'):'1Gi'}
        for environment in ['vagrant','aws']:
            with self.subTest(environment=environment):
                objects=render('platform',environment)+render('resume',environment)
                claims={(o['metadata'].get('namespace','resume'),o['metadata']['name']):o for o in objects if o['kind']=='PersistentVolumeClaim'}
                self.assertEqual(set(claims),set(expected))
                for name,claim in claims.items():
                    self.assertEqual(claim['spec']['storageClassName'],'rook-resume-rbd')
                    self.assertEqual(claim['spec']['resources']['requests']['storage'],expected[name])
                    self.assertIn('Prune=false',claim['metadata']['annotations']['argocd.argoproj.io/sync-options'])
                sc=next(o for o in objects if o['kind']=='StorageClass')
                self.assertEqual(sc['reclaimPolicy'],'Retain')
                postgres=next(o for o in objects if o['kind']=='StatefulSet' and o['metadata']['name']=='postgres')
                self.assertEqual(next(v for v in postgres['spec']['template']['spec']['volumes'] if v['name']=='data')['persistentVolumeClaim']['claimName'],'postgres-data-ceph')
                for deployment in render('resume',environment):
                    if deployment['kind']=='Deployment':
                        self.assertFalse(deployment['spec']['template']['spec']['automountServiceAccountToken'])


if __name__=='__main__':
    unittest.main()
