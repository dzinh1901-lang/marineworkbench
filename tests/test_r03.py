import json, tempfile, unittest, zipfile, copy
from pathlib import Path
from tests import original_inventory
from intake import sha, encoded, SOURCE, R15, binding
from review_records import FREEZE, OPS, IMAGE, COMMAND, PYTHON, runner, source_set, identity_maps
from workbench import inspect, render, export

class Geometry(unittest.TestCase):
    def setUp(self):
        self.fx=original_inventory.InventoryJoinTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.p=self.fx.root/'doc.json'
        self.d=self.fx.doc
        self.d['source_pins']=SOURCE['source_pins']
        for row in self.d['cases']:row['status']='SYNTHETIC'
        self.f=self.d['cases'][1]['frame']

    def receipt(self):
        self.p.write_bytes(encoded(self.d))
        return inspect(self.fx.root,self.p)

    def test_conflict_stops_all(self):
        self.f['geometry_evidence']['object_or_record']='other'
        self.f['signed_frame_evidence']=None
        r=self.receipt()
        self.assertEqual(r['status'],'REJECTED')
        self.assertEqual(r['frame_conflicts'][0]['field'],'geometry_evidence.object_or_record')
        self.assertIn(b'geared_pti_pto-starboard',render(r))
        self.assertIn(b'Conflicting geometry_evidence.object_or_record',render(r))
        self.fx.reject()

    def test_known_conflict_with_no_complete_case(self):
        for row in self.d['cases']:row['frame']['signed_frame_evidence']=None
        self.f['axes']='different'
        self.fx.reject()

    def test_only_missing(self):
        self.f['units']=None
        self.assertEqual(self.receipt()['status'],'INCOMPLETE')

    def test_alias_same_identity(self):
        before=binding(self.d['cases'][1],self.d['evidence_files'])
        self.d['evidence_files']['other']=copy.deepcopy(self.d['evidence_files']['synthetic'])
        self.f['geometry_evidence']['file_id']='other'
        self.assertEqual(self.receipt()['cases'][1]['frame_binding'],before)

    def test_unknown_coordinate_transform(self):
        self.f['claimed_transform']=[0,2,1]
        self.fx.reject()

    def test_malformed_locator(self):
        self.f['geometry_evidence']['object_or_record']=[]
        self.fx.reject()

class Intake(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.base=dict(schema='mwb-runner-evidence/1',job='fixture',runner='example',operator='A',
                  reviewer='B',authorization_ref='fixture',utc='2026-12-18T00:00:00Z',
                  decision='PASS',exit_code=0,log=self.put('log',b'fixture'))
        self.ci=dict(self.base,lane='CI',python_sha256=PYTHON,identity='acct',
                     regression_identity='acct',family='AF_UNIX',type='SOCK_STREAM',
                     operations=OPS,cleanup=True,sent=sha(b'A'),received=sha(b'A'),
                     ack_sent=sha(b'B'),ack_received=sha(b'B'))
        limits=dict(cpu_quota_us=1000,cpu_period_us=2000,memory_bytes=65536)
        self.oci=dict(self.base,lane='OCI',image=IMAGE,argv=COMMAND,engine='fixture',
                      engine_version='synthetic',uid=10001,gid=10001,
                      uid_map=[[0,20000,10002]],gid_map=[[0,30000,10002]],ready=True,
                      shutdown=True,cgroup_path='/example',requested=limits,effective=limits.copy(),
                      limits_observed=True,enforcement_log=self.put('observation',b'limits'))
    def put(self,name,raw):
        (self.root/name).write_bytes(raw)
        return dict(path=name,sha256=sha(raw))
    def read(self,doc):
        self.put(doc['lane']+'.json',encoded(doc))
        return runner(self.root,doc['lane'])
    def test_ci_never_qualifies(self):
        self.assertFalse(self.read(self.ci)['qualified'])
        self.assertEqual(runner(self.root,'OCI')['status'],'NO_RECORD')
    def test_oci_never_qualifies(self):
        self.assertEqual(self.read(self.oci)['status'],'REVIEW_REQUIRED')
        self.assertFalse(self.read(self.oci)['qualified'])
    def test_transport_failures(self):
        for k,v in [('identity','wrong'),('sent','a'*64),('ack_received','b'*64),
                    ('family','AF_INET'),('cleanup',False),('operations',OPS[:-1]),('exit_code',False)]:
            with self.subTest(k=k):self.assertRaises(ValueError,self.read,dict(self.ci,**{k:v}))
    def test_mapping_holes(self):
        for ranges in [[[10001,0,1]],[[0,0,1]],[[0,0,1],[10001,0,1]],[[0,0,10002],[1,12000,2]]]:
            self.assertRaises(ValueError,identity_maps,ranges)
    def test_split_mapping(self):
        identity_maps([[10001,10,1],[0,0,1]])
    def test_oci_rejections(self):
        for k,v in [('image','wrong'),('argv',['node','server.js']),('uid',0),('gid_map',[]),
                    ('limits_observed',False),('ready',False),('shutdown',False),
                    ('effective',dict(self.oci['effective'],memory_bytes=0))]:
            with self.subTest(k=k):self.assertRaises(ValueError,self.read,dict(self.oci,**{k:v}))
    def test_malformed_receipt_separate(self):
        self.put('CI.json',b'{')
        self.read(self.oci)
        r=inspect(self.root,None)
        self.assertTrue(r['runner_attention'])
        self.assertEqual([v['record']['status'] for v in r['returns']['runners']],['REJECTED','REVIEW_REQUIRED'])
    def test_log_change(self):
        self.read(self.ci);self.put('log',b'changed')
        self.assertRaises(ValueError,self.read,self.ci)
    def test_receipt_replay_drift(self):
        self.read(self.ci)
        a=self.root/'a.zip';p=None
        export(self.root,p,a)
        self.read(dict(self.ci,job='another'))
        self.assertRaises(ValueError,export,self.root,p,self.root/'b.zip',a)
    def index(self):
        with zipfile.ZipFile(self.root/R15,'w') as z:z.writestr('test','synthetic')
        return dict(schema='mwb-source-index/1',freeze=FREEZE,successor='ab477a7'+'0'*33,
            issuer='test',issued='test',signatory='test',controlling_ref='refs/heads/example',
            files=dict(workshop=self.put(R15,(self.root/R15).read_bytes()),
                handoff=self.put('FINAL_HANDOFF.json',b'{"release":true}'),
                revision_manifest=self.put('rev',b'fixture revision'),signoff=self.put('sign',b'fixture signature')))
    def ingest(self,d):
        raw=encoded(d);self.put('index.json',raw)
        return source_set(self.root,self.root/'index.json',sha(raw))
    def test_index_no_authority(self):
        r=self.ingest(self.index());self.assertFalse(r['execution_authorized'])
        self.assertFalse(r['history_authenticated']);self.assertEqual(r['historical_discrepancy'],'UNVERIFIED')
    def test_wrong_freeze_or_prefix(self):
        self.assertRaises(ValueError,self.ingest,dict(self.index(),freeze='bad'))
        self.assertRaises(ValueError,self.ingest,dict(self.index(),successor='ab477a7'))
    def test_missing_signature(self):
        d=self.index();del d['files']['signoff']
        self.assertRaises(ValueError,self.ingest,d)
    def test_modified_manifest(self):
        d=self.index();self.put('rev',b'unrelated')
        self.assertRaises(ValueError,self.ingest,d)
