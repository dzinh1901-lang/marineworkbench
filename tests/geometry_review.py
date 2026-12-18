"""Independent pairwise oracle for the four archived documentary cases.

Uses no production identity or fingerprint routine. The predecessor is loaded only
from the externally pinned local R02 ZIP.
"""
import copy, hashlib, itertools, sys, types, zipfile
from pathlib import Path
from tests.original_inventory import InventoryJoinTests
from inventory_join import reconcile

def expected(doc):
    def atoms(row):
        f=row['frame']
        out={k:f[k] for k in ('axes','units','origin_and_vertical_datum','frame_id') if f.get(k)}
        for k in ('geometry_evidence','signed_frame_evidence'):
            if f.get(k):
                obj=f[k]
                file=doc['evidence_files'][obj['file_id']]
                out[k+'.locator']=obj.get('object_or_record')
                out[k+'.rev']=file['revision']
                out[k+'.hash']=file['sha256']
        return {k:v for k,v in out.items() if v is not None}
    sets=[atoms(r) for r in doc['cases']]
    for l,r in itertools.combinations(sets,2):
        if any(l[k]!=r[k] for k in l.keys() & r.keys()):return 'REJECTED'
    if min(map(len,sets))<10:return 'INCOMPLETE'
    return 'READY_FOR_INDEPENDENT_DOCUMENT_REVIEW'

def variants(sample):
    for mode in ('control','alias','partial','geometry','signed','revision','partial_geometry',
                 'partial_signed','partial_revision','partial_axes','partial_origin','partial_locator'):
        d=copy.deepcopy(sample);f=d['cases'][0]['frame']
        if mode in ('alias','revision','partial_revision'):
            rec=copy.deepcopy(d['evidence_files']['synthetic'])
            if mode!='alias':rec['revision']='SYNTHETIC R99'
            d['evidence_files']['alias']=rec
            f['geometry_evidence']['file_id']='alias'
        if mode in ('geometry','partial_geometry'):
            f['geometry_evidence']['object_or_record']='different object'
        if mode in ('signed','partial_signed'):
            f['signed_frame_evidence']['object_or_record']='different declaration'
        if mode=='partial_axes':f['axes']='different axes'
        if mode=='partial_origin':f['origin_and_vertical_datum']='different origin'
        if mode=='partial_locator':
            f['geometry_evidence']['object_or_record']=None
            f['axes']='different axes'
        elif mode=='partial_signed':f['geometry_evidence']=None
        elif mode.startswith('partial'):f['signed_frame_evidence']=None
        yield mode,d

def run(file):
    raw=Path(file).read_bytes()
    if hashlib.sha256(raw).hexdigest()!='cdf10839a0a6c999b6c8cdbed420cd571e8ed454c641f97a7f17d99d836a1a7b':
        raise ValueError('R02 digest mismatch')
    with zipfile.ZipFile(file) as z:source=z.read('inventory_join.py')
    old=types.ModuleType('baseline')
    exec(compile(source,'pinned_R02/inventory_join.py','exec'),old.__dict__)
    fx=InventoryJoinTests();fx.setUp()
    try:
        print('scenario,orders,expected,R02,R02_subtotals,R03,R03_subtotals')
        for mode,d in variants(fx.doc):
            outcomes=set()
            for order in itertools.permutations(d['cases']):
                instance=dict(d,cases=list(order))
                a=old.reconcile(instance,fx.root)
                b=reconcile(instance,fx.root)
                goal=expected(instance)
                def totals(result):
                    return sum(c['physical_inventory_subtotal_t'] is not None for c in result['cases'])
                assert b['status']==goal and not b['physical_release'] and b['G0']=='HOLD'
                if goal=='REJECTED':
                    assert not totals(b) and all(x[k] is None for x in b['cases'] for k in
                         ['signed_moments_tm','subtotal_centre_m'])
                outcomes.add((goal,a['status'],totals(a),b['status'],totals(b)))
            assert len(outcomes)==1
            print(mode,24,*outcomes.pop(),sep=',')
    finally:fx.doCleanups()
if __name__=='__main__':run(sys.argv[1])
