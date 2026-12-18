"""Local documentary review only. No jobs, networking, writes to source or approvals."""
import csv, hashlib, io, json, re, tempfile, zipfile
from decimal import Decimal
from pathlib import Path, PurePosixPath
import frame_review
from inventory_join import reconcile, text_ok, CASE_KEYS
ROOT=Path(__file__).resolve().parent
HOLD=dict(G0='HOLD',QA_104='HOLD',private_cases_held=29,VP1304='HOLD',
          physical_release=False,execution_authorized=False,approval_authenticated=False)
R15='MarineWorkbench_VP1304_Workshop_R02_20261218.zip'
def require(ok,reason):
    if not ok: raise ValueError(reason)
def sha(b): return hashlib.sha256(b).hexdigest()
def pairs(items):
    d={}
    for k,v in items:
        require(k not in d,'Duplicate JSON key '+k)
        d[k]=v
    return d
def reject(s):raise ValueError('Nonfinite value '+s)
def readjson(raw):
    return json.loads(raw,object_pairs_hook=pairs,parse_float=Decimal,parse_constant=reject)
def encoded(v):
    return json.dumps(v,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(',',':'),default=str).encode()
def pin(name,digest):
    b=(ROOT/'inputs'/name).read_bytes()
    require(sha(b)==digest,'Input mismatch '+name)
    return b
PRIVATE_INPUTS = any((ROOT/'inputs'/n).exists() for n in ('live_inventory_intake.json','M130_fields.csv'))
if PRIVATE_INPUTS:
    SOURCE=readjson(pin('live_inventory_intake.json','c374dd44d2abea3f97351f10ff0472173a993489da0989dda2164ae160076b1c'))
    FIELDS=list(csv.DictReader(io.StringIO(pin('M130_fields.csv','a309ec47c5e39db801e60553a804479964593edbe3af8c92e8873dbc0c1b8254').decode())))
else:
    from sample import blank
    SOURCE,FIELDS=blank()
def relative(name):
    require(isinstance(name,str) and name and not name.startswith('/') and not any(x in name for x in ['\\',':','\x00']) and all(p not in ('','.','..') for p in name.split('/')),'Unsafe path')
    return PurePosixPath(name)
def local(root,name):
    p=root.resolve()
    for s in relative(name).parts:
        p=p/s
        require(not p.is_symlink(),'Linked evidence')
    require(p.is_file(),'Missing file '+name)
    return p
def streamhash(f):
    return hashlib.file_digest(f,'sha256').hexdigest()
def custody_record(path,role,digest):
    require(role in ('workshop','handoff','revision_manifest','signoff'),'Unknown role')
    require(path.is_file() and not path.is_symlink() and path.stat().st_size>0,'Missing or linked artifact')
    entry=dict(**HOLD,role=role,name=path.name,historical_discrepancy='UNVERIFIED')
    with path.open('rb') as src:
        entry['sha256']=streamhash(src)
        require(entry['sha256']==digest,'Independent digest mismatch')
        src.seek(0)
        if role=='workshop':
            require(path.name==R15,'Wrong workshop filename')
            output={}
            members=set()
            with zipfile.ZipFile(src) as z:
                for i in z.infolist():
                    name=i.filename.removesuffix('/')
                    relative(name)
                    require(((i.external_attr>>16)&0o170000) in (0,0o100000,0o040000) and not i.flag_bits&1,'Unsupported archive member')
                    require(name not in members and i.filename==i.orig_filename,'Ambiguous member')
                    members.add(name)
                    if not i.is_dir():
                        with z.open(i) as f:output[name]=dict(bytes=i.file_size,sha256=streamhash(f))
            require(not any(str(parent) in output for name in members
                            for parent in PurePosixPath(name).parents),'File shadows archive directory')
            require(any(v['bytes'] for v in output.values()),'Empty workshop')
            entry['members']=output
        elif role=='handoff':
            require(path.name=='FINAL_HANDOFF.json','Wrong handoff filename')
            obj=readjson(src.read())
            require(isinstance(obj,dict) and obj,'Missing external handoff record')
            entry['keys']=sorted(obj)
    return dict(entry,status='DIGEST_MATCH_ONLY')
def binding(row,files):
    frame=row.get('frame')
    return frame_review.fingerprint(frame_review.project(frame,files,text_ok))

def field_value(row,d):
    if d['kind']=='aggregate':return row['mass_items'] or row['tank_contents']
    v=row
    for key in d['path'].split('.')[1:]:
        if not isinstance(v,dict):return None
        v=v.get(key)
    return v
def review(raw,root):
    doc=readjson(raw)
    require(isinstance(doc,dict) and set(doc)==set(SOURCE),'Expected unchanged top-level inventory v1 keys')
    require(doc['source_pins']==SOURCE['source_pins'],'Historical input pins changed')
    require(isinstance(doc['cases'],list) and isinstance(doc['evidence_files'],dict),'Malformed cases or evidence')
    for row in doc['cases']:
        require(isinstance(row,dict) and set(row)==set(SOURCE['cases'][0]),'Case keys differ from inventory template')
    # Use verified snapshots so the numerical join cannot reread a changed source.
    with tempfile.TemporaryDirectory() as temp:
        tmp=Path(temp)
        for rec in doc['evidence_files'].values():
            p=local(root,rec['path'])
            data=p.read_bytes()
            require(data and sha(data)==rec['sha256'],'Evidence digest mismatch')
            dest=tmp/rec['path']
            dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.exists():require(dest.read_bytes()==data,'Conflicting references')
            else: dest.write_bytes(data)
        result=reconcile(doc,tmp)
    report=dict(HOLD,schema='mwb-document-review/3',frame_conflicts=result.get('frame_conflicts',[]),input_sha256=sha(raw),status=result['status'],
                errors=result['errors'],missing=result['missing'],open_policy='No automatic acceptance',cases=[])
    if result['errors']:return report
    rows={r['case_id']:r for r in doc['cases']}
    summaries={r['case_id']:r for r in result['cases']}
    for key in CASE_KEYS:
        row=rows[key];summary=summaries[key]
        fields=[]
        for d in FIELDS:
            if d['case']!=key:continue
            val=field_value(row,d)
            fields.append(dict(path=d['path'],packet=d['packet'],lead=d['proposed_lead'],
                state='PRESENT_REVIEW_REQUIRED' if val else 'MISSING',unit=d['unit_or_record_type'],blocks=d['blocks']))
        report['cases'].append(dict(case=key,frame_binding=binding(row,doc['evidence_files']),
           fields=fields,missing=sum(v['state']=='MISSING' for v in fields),case_check=summary['status']))
    require(len(rows)==4 and sum(len(r['fields']) for r in report['cases'])==84,'Wrong case inventory')
    return report
def safe(fn,*args):
    try:return fn(*args)
    except (ValueError,TypeError,AttributeError,KeyError,ArithmeticError,OSError,RuntimeError,zipfile.BadZipFile,EOFError,OverflowError) as e:
        return dict(HOLD,status='REJECTED',errors=[type(e).__name__+' '+str(e)],cases=[])
