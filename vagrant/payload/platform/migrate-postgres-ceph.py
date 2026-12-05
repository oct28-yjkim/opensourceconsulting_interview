"""Offline, verified local-PV -> Ceph migration, retaining the original database."""
import datetime as dt
import gzip
import hashlib
import json
import os
import subprocess
import time

import yaml
import install as p

SOURCE='postgres-data'
TARGET='postgres-data-ceph'


def get(kind,name):
    return json.loads(p.kubectl('--request-timeout=30s','-n','keycloak','get',kind,name,'-o','json',capture=True))


def claim(sts):
    return next(v for v in sts['spec']['template']['spec']['volumes'] if v['name']=='data')['persistentVolumeClaim']['claimName']


def scale(kind,name,count):
    p.kubectl('-n','keycloak','scale',kind+'/'+name,'--replicas='+str(count))
    if count:
        p.kubectl('-n','keycloak','rollout','status',kind+'/'+name,'--timeout=300s')
    else:
        label='app='+name
        for attempt in range(90):
            pods=json.loads(p.kubectl('-n','keycloak','get','pods','-l',label,'-o','json',capture=True))
            if all(pod.get('status',{}).get('phase') in ('Succeeded','Failed') for pod in pods['items']):
                return
            time.sleep(2)
        raise RuntimeError('Timed out stopping '+name)


def sql(text):
    return p.kubectl('-n','keycloak','exec','-i','postgres-0','--','psql','-XAt',
                     '-v','ON_ERROR_STOP=1','-U','postgres','-d','keycloak',data=text,capture=True)


def fingerprint():
    tables=sql("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename;\n").splitlines()
    statements=[]
    for table in tables:
        identifier='"'+table.replace('"','""')+'"'
        literal="'"+table.replace("'","''")+"'"
        statements.append(f"SELECT json_build_object('table',{literal},'rows',count(*),'digest',"
            "md5(coalesce(string_agg(md5(row_to_json(t)::text),'' ORDER BY md5(row_to_json(t)::text)),''))) "
            f'FROM public.{identifier} t;')
    rows=[json.loads(line) for line in sql('\n'.join(statements)).splitlines()]
    digest=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
    return {'tables':len(rows),'rows':sum(row['rows'] for row in rows),'sha256':digest}


def switch_claim(target):
    sts=get('statefulset','postgres')
    assert sts['spec']['replicas']==0, 'Stop PostgreSQL before switching its volume'
    index=next(i for i,v in enumerate(sts['spec']['template']['spec']['volumes']) if v['name']=='data')
    patch=[{'op':'test','path':'/spec/replicas','value':0},
           {'op':'replace','path':f'/spec/template/spec/volumes/{index}/persistentVolumeClaim/claimName','value':target}]
    p.kubectl('-n','keycloak','patch','statefulset','postgres','--type=json','--patch-file=/dev/stdin',data=json.dumps(patch))


def main():
    os.umask(0o077)
    sts=get('statefulset','postgres')
    if claim(sts)==TARGET:
        pvc=get('pvc',TARGET)
        assert pvc['spec']['storageClassName']=='rook-resume-rbd' and pvc['status']['phase']=='Bound'
        print('PostgreSQL already uses the Ceph PVC; no data was recopied.',flush=True)
        subprocess.run([os.sys.executable,str(p.ROOT/'verify.py')],check=True)
        return
    assert claim(sts)==SOURCE and sts['spec']['replicas']==1
    keycloak=get('deployment','keycloak')
    assert keycloak['spec']['replicas']==1
    source=get('pvc',SOURCE)
    assert source['spec']['storageClassName']=='interview-local' and source['status']['phase']=='Bound'
    ceph=json.loads(p.kubectl('-n','rook-ceph','get','cephcluster','rook-ceph','-o','json',capture=True))
    assert ceph['status']['phase']=='Ready' and ceph['status']['ceph']['health']!='HEALTH_ERR'
    assert ceph['status']['ceph']['capacity']['bytesAvailable']>1024**3
    assert sql("SELECT count(*) FROM pg_tablespace WHERE spcname NOT IN ('pg_default','pg_global');").strip()=='0'
    assert sql('SHOW server_version_num;').strip().startswith('17')
    stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup=p.STATE/'postgres-ceph-migration'/stamp
    backup.mkdir(mode=0o700,parents=True)
    p.private_write(backup/'original-statefulset.json',json.dumps(sts,indent=2))
    report={'started_utc':stamp,'source_pvc':SOURCE,'source_uid':source['metadata']['uid'],'target_pvc':TARGET,'phase':'prepared'}
    def record(phase):
        report['phase']=phase
        p.private_write(backup/'report.json',json.dumps(report,indent=2)+'\n')
    pvc=next(o for o in yaml.safe_load_all((p.ROOT/'resources.yaml').read_text()) if o and o['kind']=='PersistentVolumeClaim')
    assert pvc['metadata']['name']==TARGET and pvc['spec']['storageClassName']=='rook-resume-rbd'
    p.apply(pvc)
    for attempt in range(60):
        if get('pvc',TARGET)['status'].get('phase')=='Bound':
            break
        time.sleep(3)
    else: raise RuntimeError('Ceph PVC did not bind')
    report['target_uid']=get('pvc',TARGET)['metadata']['uid']
    record('target_bound')
    resumed=False
    try:
        print('Stopping Keycloak for the database migration.',flush=True)
        scale('deployment','keycloak',0)
        # Complete logical backup, including roles, remains outside Git with mode 0600.
        raw=subprocess.check_output([p.KUBECTL,'-n','keycloak','exec','postgres-0','--','pg_dumpall','-U','postgres'])
        assert b'PostgreSQL database cluster dump complete' in raw
        dump=backup/'postgres-all.sql.gz'
        dump.write_bytes(gzip.compress(raw))
        dump.chmod(0o600)
        report['backup_sha256']=hashlib.sha256(dump.read_bytes()).hexdigest()
        report['before']=fingerprint()
        print('Logical backup saved privately; fingerprinted '+str(report['before']['tables'])+' tables.',flush=True)
        sql('CHECKPOINT;')
        scale('statefulset','postgres',0)
        record('database_stopped')
        name='postgres-copy-ceph-'+stamp.lower()
        copy_script='''set -euo pipefail
trap 'echo "Copy validation failed at line $LINENO" >&2' ERR
export LC_ALL=C
test "$(cat /source/pgdata/PG_VERSION)" = 17
test ! -e /source/pgdata/postmaster.pid
test -z "$(find /source/pgdata -type l -print -quit)"
pg_controldata /source/pgdata | grep -Eq '^Database cluster state: +shut down$'
(cd /source; find pgdata -type f -exec sha256sum {} + | sort) >/tmp/source.sha256
if [ ! -e /target/pgdata ]; then cp -a /source/pgdata /target/pgdata; fi
# A CSI fsGroup mount gives the parent directory an inherited setgid bit.
# Explicitly restore PostgreSQL's private data-directory mode after copying.
chmod 700 /target/pgdata
chmod g-s /target/pgdata
(cd /target; find pgdata -type f -exec sha256sum {} + | sort) >/tmp/target.sha256
cmp /tmp/source.sha256 /tmp/target.sha256
test "$(stat -c %u:%g /target/pgdata)" = 999:999
test "$(stat -c %a /target/pgdata)" = 700
echo "PASS cold copy: $(wc -l </tmp/source.sha256) files have identical SHA256"
'''
        job={'apiVersion':'batch/v1','kind':'Job','metadata':{'name':name,'namespace':'keycloak'},
          'spec':{'backoffLimit':0,'activeDeadlineSeconds':300,'ttlSecondsAfterFinished':3600,
            'template':{'spec':{'restartPolicy':'Never','nodeSelector':{'kubernetes.io/hostname':'worker2'},
              'automountServiceAccountToken':False,
              'securityContext':{'runAsNonRoot':True,'runAsUser':999,'runAsGroup':999,'fsGroup':999,
                'fsGroupChangePolicy':'OnRootMismatch','seccompProfile':{'type':'RuntimeDefault'}},
              'containers':[{'name':'copy','image':sts['spec']['template']['spec']['containers'][0]['image'],
                'command':['bash','-ec',copy_script],
                'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,'capabilities':{'drop':['ALL']}},
                'resources':{'requests':{'cpu':'25m','memory':'32Mi'},'limits':{'memory':'128Mi'}},
                'volumeMounts':[{'name':'source','mountPath':'/source','readOnly':True},
                                {'name':'target','mountPath':'/target'},{'name':'tmp','mountPath':'/tmp'}]}],
              'volumes':[{'name':'source','persistentVolumeClaim':{'claimName':SOURCE,'readOnly':True}},
                         {'name':'target','persistentVolumeClaim':{'claimName':TARGET}},
                         {'name':'tmp','emptyDir':{'sizeLimit':'16Mi'}}]}}}}
        p.apply(job)
        try:
            for attempt in range(110):
                conditions=get('job',name).get('status',{}).get('conditions',[])
                if any(c['type']=='Failed' and c['status']=='True' for c in conditions):
                    raise RuntimeError('PostgreSQL copy Job failed; inspect the private diagnostic log')
                if any(c['type']=='Complete' and c['status']=='True' for c in conditions):
                    break
                time.sleep(3)
            else:
                raise RuntimeError('PostgreSQL copy Job did not complete')
            copy_log=p.kubectl('-n','keycloak','logs','job/'+name,capture=True)
            p.private_write(backup/'copy-verification.log',copy_log)
            print(copy_log.strip(),flush=True)
        except Exception:
            # Preserve diagnostics before deleting the temporary copy Job.
            p.private_write(backup/'copy-job.json',json.dumps(get('job',name),indent=2))
            result=subprocess.run([p.KUBECTL,'-n','keycloak','logs','job/'+name],text=True,capture_output=True)
            p.private_write(backup/'copy-failure.log',result.stdout+result.stderr)
            raise
        finally:
            p.kubectl('-n','keycloak','delete','job',name,'--ignore-not-found','--wait=true','--timeout=60s')
        record('copy_verified')
        switch_claim(TARGET)
        scale('statefulset','postgres',1)
        report['after']=fingerprint()
        assert report['after']==report['before'], 'Database contents differ after migration'
        assert claim(get('statefulset','postgres'))==TARGET
        record('database_verified')
        print('PASS all Keycloak table row counts and content fingerprints match.',flush=True)
        # From this point new writes may arrive: never silently revert to the old copy.
        resumed=True
        scale('deployment','keycloak',1)
        subprocess.run([os.sys.executable,str(p.ROOT/'verify.py')],check=True)
        record('complete')
        print('PostgreSQL now uses rook-resume-rbd / '+TARGET+'. Original local PVC retained.',flush=True)
        print('Private backup: '+str(backup),flush=True)
    except Exception:
        if not resumed:
            scale('statefulset','postgres',0)
            switch_claim(SOURCE)
            scale('statefulset','postgres',1)
            scale('deployment','keycloak',1)
            record('rolled_back_to_local')
            print('Migration failed before accepting writes; original PostgreSQL restored.',flush=True)
        else:
            record('ceph_active_verification_failed')
            print('Ceph PostgreSQL remains active; inspect verification failure without reverting newer writes.',flush=True)
        raise


if __name__=='__main__':
    main()
