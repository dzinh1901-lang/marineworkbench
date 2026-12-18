import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tests import test_r03, test_r04, test_r05
from intake import encoded, sha, readjson
from review_records import source_set
from reconciliation import check_job, check_delivery
from mesh_review import DET, WEIGHT, RATIO, WARNING, incidence, compare_maps
from workbench import inspect, render


class Job(unittest.TestCase):
    def setUp(self):
        self.fx=test_r05.Observations()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root=self.fx.fx.root

    def setup_job(self,lane):
        doc=self.fx.ci if lane=='CI' else self.fx.oci
        fields=['operator','reviewer','runner','job','authorization_ref']
        fields+=['regression_identity'] if lane=='CI' else ['engine','image','requested']
        self.info={k:doc[k] for k in fields}
        file=self.root/'assignment'
        file.write_bytes(encoded(self.info))
        digest=sha(file.read_bytes())
        def bind(t):
            t['assignment_sha256']=digest
            if lane=='CI':
                for e,n in zip(t['events'][4:8],[32,32,35,35]):
                    e['bytes']=n
        self.fx.submit(doc,bind,{'assignment_sha256':digest})
        self.doc=doc
        return self.root,lane,file,digest

    def test_bound_holds(self):
        for lane in ('OCI','CI'):
            r=check_job(*self.setup_job(lane))
            self.assertFalse(r['qualified'] or r['execution_authorized'] or r['job_authenticated'])

    def test_changed_assignment(self):
        for lane in ('OCI','CI'):
            root,_,file,digest=self.setup_job(lane)
            file.write_bytes(encoded(dict(self.info,reviewer='other')))
            self.assertRaises(ValueError,check_job,root,lane,file,digest)
            self.assertRaises(ValueError,check_job,root,lane,file,sha(file.read_bytes()))

    def test_stale_enforcement(self):
        args=self.setup_job('OCI')
        self.fx.submit(self.doc,lambda t:t.update(assignment_sha256=args[-1]),{'assignment_sha256':'old'})
        self.assertRaisesRegex(ValueError,'Enforcement assignment',check_job,*args)

    def test_different_protocol(self):
        args=self.setup_job('CI')
        self.fx.submit(self.doc,lambda t:t.update(assignment_sha256=args[-1]))
        self.assertRaisesRegex(ValueError,'capture protocol',check_job,*args)


class Delivery(unittest.TestCase):
    def setUp(self):
        fx=test_r04.Bundle()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.root=fx.path.parent
        self.plan=self.root/'comparison'
        tip=__import__('subprocess').check_output(['git','bundle','list-heads',fx.path]).decode().split()[0]
        self.index=dict(controlling_ref='refs/heads/test',successor=tip,files={})
        self.core=dict(status='HISTORY_REVIEW_REQUIRED',tip=fx.rev)
        (self.root/'snapshot').write_bytes(b'fixture snapshot')
        (self.root/'index').write_bytes(b'fixture source index')
        raw=b'fixture delivery'
        (self.root/'bytes').write_bytes(raw)
        self.spec=dict(schema='mwb-delivery-comparison/1',
            index=dict(path='index',sha256=sha(b'fixture source index')),
            core=dict(path='delta',sha256='fixture-core',ref=self.index['controlling_ref'],tip=fx.rev),
            successor=dict(path='complete',sha256=fx.args[1],ref='refs/heads/main'),
            delivered_bytes=dict(path='bytes',sha256=sha(raw)),request_path='request',snapshot_path='snapshot')

    def compare(self):
        self.plan.write_bytes(encoded(self.spec))
        # Isolate the cross-check. Use a real disposable successor bundle.
        with patch('reconciliation.source_set',return_value=self.index), patch('reconciliation.audit',return_value=self.core):
            return check_delivery(self.root,self.plan,sha(self.plan.read_bytes()))

    def test_not_scientific_authority(self):
        r=self.compare()
        self.assertEqual(r['status'],'DELIVERY_REVIEW_REQUIRED')
        self.assertFalse(r['history_authenticated'] or r['signatory_authenticated'])
        self.assertEqual(r['successor']['build_correspondence'],'UNVERIFIED')

    def test_swapped_ref(self):
        self.index['controlling_ref']='refs/heads/different'
        self.assertRaisesRegex(ValueError,'controlling ref',self.compare)

    def test_wrong_tip(self):
        self.index['successor']='a'*40
        self.assertRaisesRegex(ValueError,'Successor tip',self.compare)

    def test_byte_drift(self):
        (self.root/'bytes').write_bytes(b'changed')
        self.assertRaisesRegex(ValueError,'Delivered bytes',self.compare)

    def test_hold_survives(self):
        self.core['status']='REJECTED'
        self.assertEqual(self.compare()['status'],'REJECTED')


class Maps(unittest.TestCase):
    def row(self,criterion,owner=10):
        return dict(criterion=criterion,foam_id_0='2',msh_element_1=owner,
                    neighbour_element_1='' if criterion==DET else '11',value=0,x_m=0,y_m=0,z_m=0)

    def test_namespace_and_overlap(self):
        r,_,cells=incidence([self.row(k) for k in (DET,WEIGHT,RATIO,WARNING)])
        self.assertEqual(cells,{10,11})
        self.assertEqual(r['strict_faces'],1)
        self.assertEqual(r['strict_faces_with_warning'],1)
        self.assertEqual(r['determinant_and_face'],1)

    def test_warning_only(self):
        self.assertEqual(incidence([self.row(WARNING)])[2],set())

    def test_drift_and_duplicates(self):
        self.assertRaises(ValueError,incidence,[self.row(WEIGHT),self.row(RATIO,12)])
        self.assertRaises(ValueError,incidence,[self.row(WEIGHT)]*2)
        self.assertRaises(ValueError,compare_maps,Path(__file__),Path(__file__))

    def test_owner_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc=inspect(Path(tmp),None)
            self.assertIn(b'Loading evidence by owner',render(doc))
            self.assertEqual([sum(r['owners'][k]['missing'] for r in doc['coverage'])
                              for k in 'GWSMO'],[28,20,16,12,8])
