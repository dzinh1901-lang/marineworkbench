import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from fractions import Fraction as Q
from engineering import section, transfer, reference, export_reference
from intake import HOLD, sha
from workbench import inspect, render
from tests import test_r03

I = ((1,0,0),(0,1,0),(0,0,1))
ZERO = (0,0,0)


class Reference(unittest.TestCase):
    def test_fixture(self):
        row = section(1)
        self.assertEqual([row[k] for k in ('volume','cb_z','plane_area','supported_mass')],
                         [10,Q(8,15),12,10250])
        self.assertAlmostEqual(row['wetted_area'],21.94427190999916)
        self.assertEqual(section(2)['volume'],24)

    def test_increment(self):
        rows = reference()['rows']
        self.assertEqual(len(rows),8)
        for a,b in zip(rows,rows[1:]):
            self.assertEqual(b['volume']-a['volume'],(a['plane_area']+b['plane_area'])/8)
            self.assertEqual(b['net_vertical_force'],0)

    def test_domain(self):
        for d in [True,0,-1,2.1,Q(2001,1000),float('nan')]:
            self.assertRaises(ValueError,section,d)

    def test_scale_and_sign(self):
        for sign in (-1,1):
            self.assertEqual(transfer(I,ZERO,(1000,0,0),(0,sign,0),ZERO)[1],(0,0,sign))

    def test_inverse(self):
        r = reference()
        f,m = transfer(((0,1,0),(-1,0,0),(0,0,1)),(0,1000,500),ZERO,
                       r['target_force_N'],r['target_moment_Nm'])
        self.assertEqual(f,(30,40,-100))
        self.assertEqual(m,(-49,202,3+2*40-15))

    def test_invalid_frame(self):
        for bad in [((1,0,0),(0,1,0),(0,0,-1)),(I[0],I[0],I[2]),((2,0,0),*I[1:])]:
            self.assertRaises(ValueError,transfer,bad,ZERO,ZERO,ZERO,ZERO)

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b = Path(tmp)/'a',Path(tmp)/'b'
            export_reference(a)
            export_reference(b,a)
            self.assertEqual(a.read_bytes(),b.read_bytes())
            with zipfile.ZipFile(a) as z:
                r = json.loads(z.read('reference.json'))
                for k,v in HOLD.items():
                    self.assertEqual(r[k],v)
                for line in z.read('SHA256SUMS').decode().splitlines():
                    h,name = line.split()
                    self.assertEqual(h,sha(z.read(name)))
            self.assertRaises(FileExistsError,export_reference,b)
            a.write_bytes(a.read_bytes()+b'x')
            self.assertRaises(ValueError,export_reference,Path(tmp)/'c',a)
            self.assertFalse((Path(tmp)/'c').exists())


class Records(unittest.TestCase):
    def setUp(self):
        self.fx = test_r03.Intake()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def test_timestamp(self):
        for t in ['none','2026-12-18','2026-12-18T00:00:00+08:00']:
            self.assertRaises(ValueError,self.fx.read,dict(self.fx.ci,utc=t))

    def test_rejected_lane(self):
        for lane in ('CI','OCI'):
            self.fx.read(self.fx.ci)
            self.fx.read(self.fx.oci)
            self.fx.put(lane+'.json',b'{}')
            r = inspect(self.fx.root,None)
            self.assertEqual(r['status'],'REJECTED')
            self.assertEqual(r['inventory_status'],'INCOMPLETE')
            self.assertIn(b'REJECTED',render(r))
            self.assertEqual({v['record']['status'] for v in r['returns']['runners']},
                             {'REJECTED','REVIEW_REQUIRED'})


class Bundle(unittest.TestCase):
    def setUp(self):
        import subprocess
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        def git(*args):
            return subprocess.check_output(['git','-c','user.name=Fixture','-c','user.email=test@example.invalid',
                                            '-c','commit.gpgSign=false','-c','core.hooksPath=/dev/null',*args],
                                           cwd=root).decode().strip()
        git('init','-q','-b','main')
        (root/'a').write_bytes(b'abc')
        git('add','a')
        git('commit','-qm','first')
        self.rev = git('rev-parse','HEAD')
        git('commit','--allow-empty','-qm','last')
        git('bundle','create','complete','main')
        git('bundle','create','delta','main','^'+self.rev)
        self.path = root/'complete'
        self.tsv = root/'request'
        self.tsv.write_text('Commit\tPath\tHeld file SHA256 when available\tCandidate file SHA256\n'
                            + self.rev+'\ta\t'+sha(b'abc')+'\t'+sha(b'other')+'\n')
        self.args = [self.path,sha(self.path.read_bytes()),'refs/heads/main',self.tsv,sha(self.tsv.read_bytes())]

    def test_compare(self):
        from history import compare, audit
        result = compare(*self.args,self.rev)
        self.assertTrue(result['files'][0]['held_match'])
        self.assertFalse(result['files'][0]['candidate_match'])
        self.assertFalse(result['history_authenticated'])
        self.assertRaises(ValueError,audit,*self.args)

    def test_incomplete(self):
        from history import compare
        delta = self.path.with_name('delta')
        self.assertRaises(ValueError,compare,delta,sha(delta.read_bytes()),*self.args[2:],self.rev)

    def test_changed_inputs(self):
        from history import compare
        for i,bad in [(1,'wrong'),(2,'refs/heads/missing'),(4,'wrong')]:
            args = self.args.copy()
            args[i] = bad
            self.assertRaises(ValueError,compare,*args,self.rev)
