"""Review packets without modifying any authoritative input."""
from coverage_review import summarize, table
from review_records import runner as review_runner, source_set
import argparse,io,json,sys,zipfile
from pathlib import Path
from intake import HOLD,FIELDS,ROOT,PRIVATE_INPUTS,SOURCE,pin,encoded,readjson,sha,review,require,custody_record,safe
PACKETS={'G':'Naval_architecture','W':'Weights','S':'Structures','M':'Machinery','O':'Outfit'}
RUN=json.loads(pin('runner_fields.json','57987c4e25f0399e8483dd27d98838ab081925df8ab68e3b03e423d280a1b6c5'))
def fields(raw,expected):
    from pypdf import PdfReader
    doc=PdfReader(io.BytesIO(raw),strict=True)
    f=doc.get_fields() or {}
    require(set(f)==set(expected),'Wrong or flattened return form')
    names=[]
    for page in doc.pages:
        for widget in page.get('/Annots',[]):
            a=widget.get_object()
            if a.get('/Subtype')=='/Widget':names.append(a.get('/T'))
    require(sorted(names)==sorted(expected),'Ambiguous form controls')
    values={}
    for key,v in f.items():
        x=v.get('/V','')
        require(v.get('/FT')=='/Tx' and isinstance(x,str),'Not a text field')
        values[key]=x.strip()
    return values
def returned(folder):
    # Only field presence is exported. Entered values cannot authorize any action.
    hashes={};forms=[];lanes=[]
    def load(n,keys):
        p=folder/n
        if not p.exists() and not p.is_symlink():return None
        require(PRIVATE_INPUTS,'Owner forms require the pinned private register')
        require(p.is_file() and not p.is_symlink(),'Invalid return path')
        raw=p.read_bytes();hashes[n]=sha(raw)
        return fields(raw,keys)
    runner=load('02_Runner_assignment.pdf',RUN)
    for k,owner in [('CI','Engineering CI lead'),('OCI','Web build lead')]:
        keys=[s for s in RUN if s.startswith(k+'_')]
        absent=[s for s in keys if not runner or not runner[s]]
        try:
            record=review_runner(folder,k,runner)
        except (ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
            record={'status':'REJECTED','qualified':False,'record_sha256':None,
                    'reason':type(exc).__name__}
            candidate=folder/(k+'.json')
            if candidate.is_file() and not candidate.is_symlink():
                record['record_sha256']=sha(candidate.read_bytes())
        lanes.append(dict(record=record,lane=k,owner=owner,missing=absent,qualified=False,
             status='NO_RETURN' if runner is None else 'INCOMPLETE' if absent else 'REVIEW_REQUIRED'))
    for k,role in PACKETS.items():
        rows=[(i,d) for i,d in enumerate(FIELDS,1) if d['packet']==k]
        ix=[f'{k}_index_{i}' for i in range(4)]
        values=load('M130_'+role+'.pdf',ix+[f'{k}_{i}_{kind}' for i,d in rows for kind in ('value','source')])
        absent=[key for key in ix if not values or not values[key]]
        for i,d in rows:
            state='NO_RETURN'
            if values is not None:
                v=values[f'{k}_{i}_value'];s=values[f'{k}_{i}_source']
                state=('BLANK' if not v and not s else 'EVIDENCE_MISSING' if not s else
                       'GAP_OR_REFERENCE_ONLY' if not v else 'INDEX_INCOMPLETE' if absent else 'REVIEW_REQUIRED')
            forms.append(dict(index=i,path=d['path'],packet=k,missing_index=absent,state=state))
    return dict(hashes=hashes,fields=sorted(forms,key=lambda r:r['index']),runners=lanes)
def inspect(folder,intake):
    require(folder.is_dir(),'Missing returns directory')
    r=review(intake.read_bytes() if intake is not None else encoded(SOURCE),folder)
    r['input_mode']='PINNED_TEMPLATE' if PRIVATE_INPUTS else 'SYNTHETIC_ONLY'
    r['returns']=returned(folder)
    r['schema']='mwb-intake-receipt/6'
    r['inventory_status']=r['status']
    if any(lane['record']['status']=='REJECTED' for lane in r['returns']['runners']):
        r['runner_attention']=True
        r['status']='REJECTED'
    states={x['path']:x['state'] for x in r['returns']['fields']}
    for case in r['cases']:
        for field in case['fields']:
            present=field['state']=='PRESENT_REVIEW_REQUIRED'
            filled=states[field['path']]=='REVIEW_REQUIRED'
            field['alignment']=('BOTH_REQUIRE_REVIEW' if present and filled else
                                'INVENTORY_ONLY' if present else 'FORM_ONLY' if filled else 'OPEN')
    r['coverage']=summarize(r['cases'])
    r['physical_M130']='HOLD'
    r['roof_study']={'mesh_owner':'UNVERIFIED','independent_QA':'UNVERIFIED','authorized':False}
    tools=['coverage_review.py','workbench.py','frame_review.py','review_records.py','observations.py','inventory_join.py',
           'intake.py','inputs/runner_fields.json','sample.py']
    if PRIVATE_INPUTS:
        tools.extend(['inputs/M130_fields.csv','inputs/live_inventory_intake.json','MarineWorkbench_Implementation.html'])
    r['tool_sha256']={k:sha((ROOT/k).read_bytes()) for k in tools}
    return r
def render(r):
    if not PRIVATE_INPUTS:
        import sample
        return sample.render(r)
    original=(ROOT/'MarineWorkbench_Implementation.html').read_bytes()
    require(sha(original)=='70bb76d73ddbdf27989071c73927d1d1cd2d7f9fa727bfad90bba161175061b6','Plan changed')
    start,rest=original.decode().split('const db=',1)
    body,tail=rest.split(';\nconst config=',1)
    db=json.loads(body)
    forms={x['path']:x for x in r['returns']['fields']}
    joint={v['path']:v['state'] for item in r['cases'] for v in item['fields']}
    align={v['path']:v['alignment'] for item in r['cases'] for v in item['fields']}
    for item in db['M130']:
        item['alignment']=align.get(item['path'],'UNAVAILABLE')
        item.update(return_form=forms[item['path']]['state'],inventory=joint.get(item['path'],'REJECTED'),approval='OPEN / independent review required')
    for lane in r['returns']['runners']:
        row=db['Actions'][3 if lane['lane']=='CI' else 4]
        row['receipt']=lane['status']
        row['evidence_scope']=lane['record'].get('scope','NO_USABLE_RECORD')
        row['form_conflicts']=','.join(lane['record'].get('issues',[]))
        row['evidence_record']=lane['record']['status']
        row['runner_qualified']='NO / independent job verification required'
        row['missing_receipt_fields']=' • '.join(lane['missing'])
    n=sum(x=='MISSING' for x in joint.values())
    banner=f"<aside><strong>Documentary intake • {r['status']}</strong><br>Inventory • {r['inventory_status']}. Gaps in the original 84 paths: {n if joint else 'unknown'}. Returned PDFs: {len(r['returns']['hashes'])} of 6. A completed form still needs independent review.<br>Receipt SHA-256: <code style='overflow-wrap:anywhere'>{sha(encoded(r))}</code></aside>"
    import html
    notes=['Physical M130 held. Form presence and inventory presence are checked separately.',
           'VP1304 row 8360 face 4 held. Mesh owner and independent QA approvals are both unverified.']
    for c in r['frame_conflicts']:
        groups=' versus '.join(', '.join(g) for g in c['case_groups'])
        notes.append('Conflicting '+c['field']+' — '+groups)
    for lane in r['returns']['runners']:
        notes.append(lane['lane']+' evidence: '+lane['record']['status']+' · '+lane['record'].get('scope','NO_USABLE_RECORD')+' · qualification held')
    banner=banner.replace('</aside>','<br>'+'<br>'.join(html.escape(note) for note in notes)+'</aside>')
    start=start.replace('<main><nav','<main>'+banner+table(r['coverage'])+'<nav').replace('Implementation plan</h1>','R06 · Evidence review</h1>')
    tail=tail.replace("$('aside')","$('nav + aside')").replace('All entries remain open.', 'All approvals remain open. Search BLANK, NO_RETURN, EVIDENCE_MISSING or REVIEW_REQUIRED to filter returns.')
    return (start+'const db='+json.dumps(db,ensure_ascii=False).replace('<','\\u003c')+';\nconst config='+tail).encode()
def export(folder,intake,output,prior=None):
    report=inspect(folder,intake)
    raw=encoded(report)
    if prior:
        require(verify(prior)==raw,'Evidence or implementation changed since prior export')
    files={'receipt.json':raw,'Review.html':render(report)}
    files['SHA256SUMS']=''.join(f'{sha(b)}  {k}\n' for k,b in files.items()).encode()
    data=io.BytesIO()
    with zipfile.ZipFile(data,'w') as z:
        for k,b in files.items():z.writestr(zipfile.ZipInfo(k),b)
    with output.open('xb') as f:f.write(data.getvalue())
    return dict(HOLD,status=report['status'],input_mode=report['input_mode'],receipt_sha256=sha(raw),export_sha256=sha(data.getvalue()),replay=bool(prior))
def verify(path):
    with zipfile.ZipFile(path) as z:
        require(z.namelist()==['receipt.json','Review.html','SHA256SUMS'],'Invalid report members')
        raw=z.read('receipt.json');r=readjson(raw)
        require(r.get('schema')=='mwb-intake-receipt/6','Use the matching prior version for old receipts')
        require(all(r.get(k)==v for k,v in HOLD.items()) and z.read('Review.html')==render(r),'Modified report')
        require(z.read('SHA256SUMS').decode()==''.join(f'{sha(z.read(k))}  {k}\n' for k in z.namelist()[:2]),'Report checksum mismatch')
        return raw
def main():
    p=argparse.ArgumentParser()
    cmd=p.add_subparsers(dest='command',required=True)
    s=cmd.add_parser('flag-map')
    s.add_argument('baseline',type=Path);s.add_argument('guarded',type=Path)
    for name in ('delivery','job'):
        s=cmd.add_parser(name)
        s.add_argument('directory',type=Path)
        if name=='job':
            s.add_argument('lane',choices=['CI','OCI'])
        s.add_argument('document',type=Path)
        s.add_argument('digest')
    s=cmd.add_parser('capture-ci')
    s.add_argument('assignment',type=Path);s.add_argument('digest');s.add_argument('output',type=Path)
    s=cmd.add_parser('snapshot');s.add_argument('archive',type=Path)
    s=cmd.add_parser('history')
    s.add_argument('bundle',type=Path);s.add_argument('digest');s.add_argument('ref')
    s.add_argument('requests',type=Path);s.add_argument('request_digest');s.add_argument('archive',type=Path)
    s=cmd.add_parser('reference');s.add_argument('output',type=Path);s.add_argument('--replay',type=Path)
    s=cmd.add_parser('review');s.add_argument('directory',type=Path);s.add_argument('output',type=Path)
    s.add_argument('--inventory',type=Path,default=ROOT/'inputs/live_inventory_intake.json' if PRIVATE_INPUTS else None)
    s.add_argument('--replay',type=Path)
    s=cmd.add_parser('source');s.add_argument('role',choices=['workshop','handoff','revision_manifest','signoff'])
    s.add_argument('artifact',type=Path);s.add_argument('digest')
    s=cmd.add_parser('sources');s.add_argument('directory',type=Path);s.add_argument('index',type=Path);s.add_argument('digest')
    a=p.parse_args()
    try:
        if a.command=='flag-map':
            from mesh_review import compare_maps
            result=compare_maps(a.baseline,a.guarded)
        elif a.command=='job':
            from reconciliation import check_job
            result=check_job(a.directory,a.lane,a.document,a.digest)
        elif a.command=='delivery':
            from reconciliation import check_delivery
            result=check_delivery(a.directory,a.document,a.digest)
        elif a.command=='capture-ci':
            from runner_capture import capture
            result=capture(a.assignment,a.digest,a.output)
        elif a.command=='snapshot':
            from frozen import snapshot
            result=snapshot(a.archive)[0]
        elif a.command=='history':
            from history import audit
            result=audit(a.bundle,a.digest,a.ref,a.requests,a.request_digest,a.archive)
        elif a.command=='reference':
            from engineering import export_reference
            result=export_reference(a.output,a.replay)
        elif a.command=='review':
            result=export(a.directory,a.inventory,a.output,a.replay)
        elif a.command=='sources':
            result=source_set(a.directory,a.index,a.digest)
        else:
            result=custody_record(a.artifact,a.role,a.digest)
    except Exception as exc:
        result=dict(HOLD,status='REJECTED',reason=str(exc))
    print(json.dumps(result,indent=2))
    return 2 if result['status']=='REJECTED' else 3
if __name__=='__main__':sys.exit(main())
