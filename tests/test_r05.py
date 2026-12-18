import unittest
import zipfile
from tests import test_r03, test_r04
from intake import R15, encoded, sha, custody_record
from review_records import runner, OPS
from workbench import inspect
from frozen import compare_tree
from history import compare, audit


class Custody(unittest.TestCase):
    def setUp(self):
        self.fixture = test_r04.Bundle()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.args = self.fixture.args

    def test_short_request(self):
        with self.assertRaisesRegex(ValueError,'complete frozen request'):
            audit(*self.args)

    def test_descendant_cannot_pose_as_predecessor(self):
        import subprocess
        tip = subprocess.check_output(['git','bundle','list-heads',self.args[0]]).decode().split()[0]
        p = self.args[3]
        p.write_text(p.read_text()+tip+'\ta\t\t\n')
        self.args[4] = sha(p.read_bytes())
        with self.assertRaisesRegex(ValueError,'merge-base'):
            compare(*self.args,self.fixture.rev)

    def test_held_mismatch(self):
        p = self.args[3]
        p.write_text(p.read_text().replace(sha(b'abc'),sha(b'bad')))
        self.args[4] = sha(p.read_bytes())
        report=compare(*self.args,self.fixture.rev)
        self.assertEqual(report['status'],'REJECTED')
        self.assertEqual(report['held_mismatch_rows'],[1])

    def test_exact_blob(self):
        result=compare(*self.args,self.fixture.rev,{"a":"f2ba8f84ab5c1bce84a7b441cb1959cfc7093b7f"})
        self.assertTrue(result["export_comparison"]["subset_match"])
        self.assertFalse(result["execution_authorized"])

    def test_export_drift(self):
        report=compare(*self.args,self.fixture.rev,{'a':'invalid','b':'missing'})
        self.assertEqual(report['status'],'REJECTED')
        self.assertEqual(report['export_comparison']['missing'],['b'])
        self.assertEqual(report['export_comparison']['changed'],['a'])

    def test_links(self):
        tree=compare_tree(b'120000 blob abc\ta\0',{'a':'abc'})
        self.assertFalse(tree['subset_match'])

    def test_ambiguous_workshop(self):
        path=self.args[0].parent/R15
        for names in [('dir','dir/file'),('dir/','dir'),('dir/file','dir')]:
            with zipfile.ZipFile(path,'w') as z:
                for name in names:
                    z.writestr(name,b'item')
            self.assertRaises(ValueError,custody_record,path,'workshop',sha(path.read_bytes()))


class Observations(unittest.TestCase):
    def setUp(self):
        self.fx=test_r03.Intake()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.ci=dict(self.fx.ci,schema='mwb-runner-evidence/2')
        self.oci=dict(self.fx.oci,schema='mwb-runner-evidence/2')

    def submit(self,doc,changes=None,limits=None):
        trace={k:doc[k] for k in ('lane','runner','job','utc','authorization_ref')}
        trace['schema']='mwb-observations/1'
        if doc['lane']=='CI':
            events=[dict(op=k,errno=0) for k in OPS+['cleanup']]
            for event,key in zip(events[4:8],('sent','received','ack_sent','ack_received')):
                event.update(bytes=1,sha256=doc[key])
            trace.update(events=events,removed=True,path='/tmp/fixture.sock',
                         **{k:doc[k] for k in ('identity','python_sha256','family','type')})
        else:
            trace.update(container_id='fixture',uid_map='0 20000 10002',gid_map='0 30000 10002',
                setup=dict(uid=0,gid=0,parent_uid=20000,parent_gid=30000),
                app=dict(uid=10001,gid=10001,parent_uid=30001,parent_gid=40001),
                **{k:doc[k] for k in ('engine','engine_version','image','argv','cgroup_path','ready','exit_code')})
            obs={k:trace[k] for k in ('container_id','job','runner','utc','cgroup_path')}
            obs.update(schema='mwb-cgroup-v2/1',membership='0::/example',
                       before=dict(nr_throttled=2,memory_events_max=0),
                       after=dict(nr_throttled=3,memory_events_max=2),
                       **{'memory.max':'65536','cpu.max':'1000 2000'})
            obs.update(limits or {})
            doc['enforcement_log']=self.fx.put('obs',encoded(obs))
        if changes:
            changes(trace)
        doc['log']=self.fx.put(doc['lane']+'.trace',encoded(trace))
        return self.fx.read(doc)

    def test_both_lanes_held(self):
        for d in [self.ci,self.oci]:
            result=self.submit(d)
            self.assertEqual(result['scope'],'OBSERVATIONS_CONSISTENT')
            self.assertFalse(result['qualified'])

    def test_inconsistent_stream(self):
        for fn in [lambda t:t.update(job='other'),lambda t:t.update(removed=False),
                   lambda t:t['events'].pop(),lambda t:t['events'][4].update(errno=1),
                   lambda t:t['events'][5].update(bytes=2),lambda t:t['events'][6].update(sha256='bad')]:
            self.assertRaises(ValueError,self.submit,self.ci,fn)

    def test_no_empty_transfers(self):
        self.assertRaises(ValueError,self.fx.read,dict(self.fx.ci,sent=sha(b''),received=sha(b'')))

    def test_mapping_or_image_drift(self):
        for fn in [lambda t:t['app'].update(parent_uid=0),lambda t:t['setup'].update(gid=1),
                   lambda t:t.update(uid_map='0 1 10'),lambda t:t.update(image='drift')]:
            self.assertRaises(ValueError,self.submit,self.oci,fn)

    def test_cgroup_drift(self):
        for obs in [{'cpu.max':'max 2000'},{'memory.max':'max'},{'membership':'0::/'},
                    {'container_id':'other'},{'after':dict(nr_throttled=2,memory_events_max=1)}]:
            self.assertRaises(ValueError,self.submit,self.oci,None,obs)

    def test_form_conflict(self):
        self.submit(self.ci)
        form={'CI_'+str(i)+'_field':'' for i in range(9)}
        form['CI_7_field']='BLOCKED'
        form['CI_1_field']='different'
        r=runner(self.fx.root,'CI',form)
        self.assertEqual(r['status'],'REJECTED')
        self.assertEqual(r['issues'],['runner','decision'])

    def test_legacy_label(self):
        self.assertEqual(self.fx.read(self.fx.ci)['scope'],'DECLARATION_ONLY')

    def test_no_backfill(self):
        r=inspect(self.fx.root,None)
        self.assertEqual([sum(f['alignment']=='OPEN' for f in c['fields']) for c in r['cases']],[21]*4)
        self.assertFalse(r['roof_study']['authorized'])
        self.assertEqual(r['physical_M130'],'HOLD')


class Capture(unittest.TestCase):
    def test_short_and_split_reads(self):
        from runner_capture import read_exact
        from unittest.mock import Mock
        self.assertEqual(read_exact(Mock(recv=Mock(side_effect=[b'1',b'23'])),3),b'123')
        self.assertRaises(ValueError,read_exact,Mock(recv=Mock(return_value=b'')),1)

    def test_preflight_and_transcript(self):
        from runner_capture import capture
        from unittest.mock import patch
        import tempfile
        import os
        from pathlib import Path
        def simulate(path,events):
            events.extend(dict(op=name,errno=0) for name in OPS+['cleanup'])
            for e in events[4:8]:
                e.update(bytes=1,sha256=sha(b'X'))
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'assignment'
            target=Path(tmp)/'result'
            info=dict(job='test',runner='fixture',operator='A',reviewer='B',authorization_ref='test',
                      regression_identity=f'{os.geteuid()}:{os.getegid()}')
            f.write_bytes(encoded(info))
            digest=sha(f.read_bytes())
            with patch('runner_capture.exchange',side_effect=simulate) as simulated:
                self.assertRaises(ValueError,capture,f,'wrong',target)
                with patch('runner_capture.streamhash',return_value='wrong'):
                    self.assertRaises(ValueError,capture,f,digest,target)
                simulated.assert_not_called()
                with patch('runner_capture.streamhash',return_value=self.pin()):
                    result=capture(f,digest,target)
                    self.assertFalse(result['qualified'])
                    self.assertEqual(result['scope'],'OBSERVATIONS_CONSISTENT')
                    self.assertRaises(FileExistsError,capture,f,digest,target)
                simulated.assert_called_once()

    @staticmethod
    def pin():
        from review_records import PYTHON
        return PYTHON

    def test_simulated_exchange(self):
        from runner_capture import exchange
        from unittest.mock import MagicMock, patch
        server,client,peer = [MagicMock() for _ in range(3)]
        for sock in (server,client,peer):
            sock.__enter__.return_value=sock
        server.accept.return_value=(peer,None)
        client.sendall.side_effect=lambda data:setattr(peer.recv,'return_value',data)
        peer.sendall.side_effect=lambda data:setattr(client.recv,'return_value',data)
        events=[]
        with patch('runner_capture.socket.socket',side_effect=[server,client]), \
             patch('runner_capture.os.unlink') as cleanup:
            exchange('/fixture/s',events)
            cleanup.assert_called_once_with('/fixture/s')
        self.assertEqual([e['op'] for e in events],OPS+['cleanup'])
        self.assertEqual([e['bytes'] for e in events[4:8]],[32,32,35,35])
        self.assertEqual(events[4]['sha256'],events[5]['sha256'])
        self.assertEqual(events[6]['sha256'],events[7]['sha256'])

    def test_orphan_trace(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'CI.trace').write_bytes(b'{}')
            self.assertEqual(inspect(Path(tmp),None)['status'],'REJECTED')
