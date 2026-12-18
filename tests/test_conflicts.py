"""R06 regression witnesses. Disposable files only, no live jobs."""
import unittest
from intake import sha
from tests import test_r05, test_r06
from workbench import inspect


class TraceConflicts(unittest.TestCase):
    def setUp(self):
        self.fx = test_r05.Observations()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def test_failed_launch_cannot_look_consistent(self):
        for doc in (self.fx.ci, self.fx.oci):
            with self.subTest(lane=doc['lane']):
                with self.assertRaises(ValueError):
                    self.fx.submit(doc, lambda t: t.update(error='PermissionError', errno=1))
                report = inspect(self.fx.fx.root, None)
                self.assertEqual(report['status'], 'REJECTED')
                self.assertFalse(report['execution_authorized'])

    def test_stream_event_error(self):
        with self.assertRaises(ValueError):
            self.fx.submit(self.fx.ci, lambda t: t['events'][1].update(error='TimeoutError'))

    def test_failed_limits_observation(self):
        for extra in ({'errno':1}, {'decision':'BLOCKED'}, {'exit_code':-1}, {'errno':False}):
            with self.subTest(extra=extra):
                self.assertRaises(ValueError,self.fx.submit,self.fx.oci,None,extra)

    def test_declared_failure(self):
        self.fx.ci.update(error='permission denied')
        self.assertRaises(ValueError,self.fx.submit,self.fx.ci)

    def test_null_error_and_integer_zero(self):
        result=self.fx.submit(self.fx.ci,lambda t:t.update(error=None,errno=0))
        self.assertEqual(result['scope'],'OBSERVATIONS_CONSISTENT')
        self.assertFalse(result['qualified'])


class ArtifactConflicts(unittest.TestCase):
    def setUp(self):
        self.fx=test_r06.Delivery()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def substitute(self,key,copy):
        src=self.fx.root/self.fx.spec[key]
        path=self.fx.root/'bytes' if copy else src
        path.write_bytes(src.read_bytes())
        self.fx.spec['delivered_bytes']=dict(path=path.name,sha256=sha(path.read_bytes()))
        with self.assertRaisesRegex(ValueError,'Repeated source evidence'):
            self.fx.compare()

    def test_request_as_delivery(self):
        self.substitute('request_path',False)

    def test_renamed_request(self):
        self.substitute('request_path',True)

    def test_renamed_snapshot(self):
        self.substitute('snapshot_path',True)

    def test_index_member_as_bundle(self):
        self.fx.index['files']={'workshop':{'sha256':self.fx.spec['successor']['sha256']}}
        with self.assertRaisesRegex(ValueError,'Repeated source evidence'):
            self.fx.compare()
